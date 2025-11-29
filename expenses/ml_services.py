import logging
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.naive_bayes import MultinomialNB
from sklearn.feature_extraction.text import TfidfVectorizer

from .models import Expense

logger = logging.getLogger(__name__)


STOPWORDS = {
    'a', 'about', 'above', 'after', 'again', 'against', 'all', 'am', 'an', 'and',
    'any', 'are', 'as', 'at', 'be', 'because', 'been', 'before', 'being', 'below',
    'between', 'both', 'but', 'by', 'could', 'did', 'do', 'does', 'doing', 'down',
    'during', 'each', 'few', 'for', 'from', 'further', 'had', 'has', 'have',
    'having', 'he', 'her', 'here', 'hers', 'herself', 'him', 'himself', 'his',
    'how', 'i', 'if', 'in', 'into', 'is', 'it', 'its', 'itself', 'just', 'me',
    'more', 'most', 'my', 'myself', 'no', 'nor', 'not', 'now', 'of', 'off', 'on',
    'once', 'only', 'or', 'other', 'our', 'ours', 'ourselves', 'out', 'over',
    'own', 's', 'same', 'she', 'should', 'so', 'some', 'such', 't', 'than', 'that',
    'the', 'their', 'theirs', 'them', 'themselves', 'then', 'there', 'these',
    'they', 'this', 'those', 'through', 'to', 'too', 'under', 'until', 'up',
    'very', 'was', 'we', 'were', 'what', 'when', 'where', 'which', 'while', 'who',
    'whom', 'why', 'will', 'with', 'you', 'your', 'yours', 'yourself',
    'yourselves'
}


def preprocess_text(text: str) -> str:
    if text is None:
        text = ''
    if not isinstance(text, str):
        text = str(text)
    tokens = pd.Series(text.lower().split())
    tokens = tokens[tokens.apply(str.isalnum)]
    tokens = [t for t in tokens if t not in STOPWORDS]
    return ' '.join(tokens)


@dataclass
class CategoryModels:
    vectorizer: TfidfVectorizer
    random_forest: RandomForestClassifier
    logistic: LogisticRegression
    naive_bayes: MultinomialNB


category_models: CategoryModels | None = None


def _train_category_models() -> CategoryModels | None:
    global category_models
    try:
        base_data = pd.read_csv('dataset.csv')
        base_data['clean_description'] = base_data['description'].apply(preprocess_text)

        expense_qs = Expense.objects.exclude(description__isnull=True).exclude(category__isnull=True)
        expense_df = pd.DataFrame(expense_qs.values('description', 'category'))
        if not expense_df.empty:
            expense_df['clean_description'] = expense_df['description'].apply(preprocess_text)
            data = pd.concat([base_data, expense_df], ignore_index=True)
        else:
            data = base_data

        vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        X = vectorizer.fit_transform(data['clean_description'])
        y = data['category']

        rf = RandomForestClassifier(n_estimators=250, random_state=42)
        rf.fit(X, y)

        logistic = LogisticRegression(max_iter=500, multi_class='auto')
        logistic.fit(X, y)

        nb = MultinomialNB()
        nb.fit(X, y)

        category_models = CategoryModels(
            vectorizer=vectorizer,
            random_forest=rf,
            logistic=logistic,
            naive_bayes=nb,
        )
    except Exception as exc:
        logger.exception("Failed to train category models: %s", exc)
        category_models = None
    return category_models


def get_category_models() -> CategoryModels | None:
    global category_models
    if category_models is None:
        category_models = _train_category_models()
    return category_models


def predict_category(description: str) -> Dict[str, str] | None:
    models = get_category_models()
    if not models:
        return None
    vector = models.vectorizer.transform([preprocess_text(description)])
    rf_pred = models.random_forest.predict(vector)[0]
    log_pred = models.logistic.predict(vector)[0]
    nb_pred = models.naive_bayes.predict(vector)[0]
    votes = Counter([rf_pred, log_pred, nb_pred])
    final_pred = votes.most_common(1)[0][0]

    probability_bag: Counter[str] = Counter()
    models_with_prob = 0

    def accumulate(model):
        nonlocal models_with_prob
        if hasattr(model, 'predict_proba'):
            proba = model.predict_proba(vector)[0]
            for label, score in zip(model.classes_, proba):
                probability_bag[label] += float(score)
            models_with_prob += 1

    accumulate(models.random_forest)
    accumulate(models.logistic)
    accumulate(models.naive_bayes)

    suggestions = []
    if models_with_prob:
        suggestions = [
            {
                'label': label,
                'score': round(probability_bag[label] / models_with_prob, 4)
            }
            for label in probability_bag
        ]
        suggestions.sort(key=lambda item: item['score'], reverse=True)

    return {
        'final_prediction': final_pred,
        'random_forest': rf_pred,
        'logistic_regression': log_pred,
        'naive_bayes': nb_pred,
        'suggestions': suggestions[:5]
    }


def _expense_dataframe(user) -> pd.DataFrame:
    qs = Expense.objects.filter(owner=user).values('amount', 'date', 'category')
    df = pd.DataFrame(qs)
    if df.empty:
        return df
    df['amount'] = df['amount'].astype(float)
    df['date'] = pd.to_datetime(df['date'])
    return df


def forecast_monthly_expenses(user, months_ahead: int = 3) -> List[Dict[str, float]]:
    df = _expense_dataframe(user)
    if df.empty:
        return []

    monthly = (
        df.set_index('date')
        .resample('M')['amount']
        .sum()
        .reset_index()
    )
    if len(monthly) < 2:
        return []

    monthly['month_index'] = np.arange(len(monthly)).reshape(-1, 1)
    model = LinearRegression()
    model.fit(monthly[['month_index']], monthly['amount'])

    future_idx = np.arange(len(monthly), len(monthly) + months_ahead).reshape(-1, 1)
    predictions = model.predict(future_idx)

    future_dates = pd.date_range(
        start=monthly['date'].max() + pd.offsets.MonthBegin(),
        periods=months_ahead,
        freq='MS'
    )

    return [
        {'month': date.strftime('%Y-%m'), 'predicted_amount': round(max(pred, 0), 2)}
        for date, pred in zip(future_dates, predictions)
    ]


def detect_anomalies(user, contamination: float = 0.1) -> List[Dict[str, str | float]]:
    df = _expense_dataframe(user)
    if len(df) < 5:
        return []

    df['day_of_week'] = df['date'].dt.dayofweek
    df['day_of_month'] = df['date'].dt.day
    feature_df = df[['amount', 'day_of_week', 'day_of_month']]

    iso = IsolationForest(contamination=contamination, random_state=42)
    preds = iso.fit_predict(feature_df)

    anomalies = df[preds == -1]
    return [
        {
            'amount': round(row['amount'], 2),
            'date': row['date'].strftime('%Y-%m-%d'),
            'category': row['category'],
        }
        for _, row in anomalies.iterrows()
    ]


