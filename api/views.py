# api/views.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

import pandas as pd

from expenses.ml_services import predict_category, preprocess_text


class PredictCategory(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user_input = request.data.get('description', '')
        if not user_input:
            return Response(
                {'detail': 'Description is required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        predictions = predict_category(user_input)
        if not predictions:
            return Response(
                {'detail': 'Unable to load ML models.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        return Response(
            {
                'predicted_category': predictions['final_prediction'],
                'details': predictions,
                'suggestions': predictions.get('suggestions', [])
            },
            status=status.HTTP_200_OK
        )


class UpdateDataset(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        new_data = request.data.get('new_data') or {}
        description = new_data.get('description')
        category = new_data.get('category')

        if not description or not category:
            return Response(
                {'detail': 'Both description and category are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        data = pd.read_csv('dataset.csv')
        if 'clean_description' not in data.columns:
            data['clean_description'] = data['description'].apply(preprocess_text)

        new_row = {
            'description': description,
            'category': category,
            'clean_description': preprocess_text(description)
        }

        data = pd.concat([data, pd.DataFrame([new_row])], ignore_index=True)
        data.to_csv('dataset.csv', index=False)

        return Response({'status': 'updated'}, status=status.HTTP_200_OK)
