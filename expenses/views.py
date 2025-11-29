from django.shortcuts import render, redirect, HttpResponseRedirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.core.mail import send_mail
from django.conf import settings
from django.db.models import Q

from .models import Category, Expense, ExpenseLimit
from userpreferences.models import UserPreference

from .ml_services import (
    predict_category as ml_predict_category,
    forecast_monthly_expenses,
    detect_anomalies,
)
from .nlp_utils import parse_quick_add_text
from .ocr_service import extract_receipt_data

import datetime
from datetime import date
import json
import requests
import os
import tempfile
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile

# --- Helper function ---
def get_expense_of_day(user):
    current_date = date.today()
    expenses = Expense.objects.filter(owner=user, date=current_date)
    total_expenses = sum(exp.amount for exp in expenses)
    return total_expenses

# --- Views ---
@login_required(login_url='/authentication/login')
def index(request):
    categories = Category.objects.all()
    expenses = Expense.objects.filter(owner=request.user)

    sort_order = request.GET.get('sort')
    if sort_order == 'amount_asc':
        expenses = expenses.order_by('amount')
    elif sort_order == 'amount_desc':
        expenses = expenses.order_by('-amount')
    elif sort_order == 'date_asc':
        expenses = expenses.order_by('date')
    elif sort_order == 'date_desc':
        expenses = expenses.order_by('-date')

    paginator = Paginator(expenses, 5)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    try:
        currency = UserPreference.objects.get(user=request.user).currency
    except UserPreference.DoesNotExist:
        currency = None

    context = {
        'expenses': expenses,
        'page_obj': page_obj,
        'currency': currency,
        'sort_order': sort_order,
    }
    return render(request, 'expenses/index.html', context)


def home(request):
    return render(request, 'home.html')


@login_required(login_url='/authentication/login')
def add_expense(request):
    categories = Category.objects.all()
    context = {'categories': categories, 'values': request.POST}

    if request.method == 'GET':
        return render(request, 'expenses/add_expense.html', context)

    if request.method == 'POST':
        amount = request.POST.get('amount')
        description = request.POST.get('description')
        date_str = request.POST.get('expense_date')
        predicted_category = request.POST.get('category')
        initial_predicted_category = request.POST.get('initial_predicted_category')

        if not amount or not description:
            messages.error(request, 'Amount and description are required')
            return render(request, 'expenses/add_expense.html', context)

        # Update dataset if user changed predicted category
        if predicted_category != initial_predicted_category:
            new_data = {'description': description, 'category': predicted_category}
            update_url = 'http://127.0.0.1:8000/api/update-dataset/'
            requests.post(update_url, json={'new_data': new_data})

        try:
            expense_date = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
            if expense_date > date.today():
                messages.error(request, 'Date cannot be in the future')
                return render(request, 'expenses/add_expense.html', context)

            user = request.user
            expense_limit = ExpenseLimit.objects.filter(owner=user).first()
            daily_limit = expense_limit.daily_expense_limit if expense_limit else 5000

            total_today = get_expense_of_day(user) + float(amount)
            if total_today > daily_limit:
                send_mail(
                    subject='Daily Expense Limit Exceeded',
                    message=f'Hello {user.username},\n\nYour expenses for today exceed your daily limit.',
                    from_email=settings.EMAIL_HOST_USER,
                    recipient_list=[user.email],
                    fail_silently=False
                )
                messages.warning(request, 'Your expenses exceed your daily limit')

            Expense.objects.create(
                owner=user,
                amount=amount,
                date=expense_date,
                category=predicted_category,
                description=description
            )
            messages.success(request, 'Expense saved successfully')
            return redirect('expenses')
        except ValueError:
            messages.error(request, 'Invalid date format')
            return render(request, 'expenses/add_expense.html', context)


@login_required(login_url='/authentication/login')
def expense_edit(request, id):
    expense = Expense.objects.filter(pk=id, owner=request.user).first()
    if not expense:
        messages.error(request, 'Expense not found.')
        return redirect('expenses')

    categories = Category.objects.all()
    context = {
        'expense': expense,
        'values': expense,
        'categories': categories,
    }

    if request.method == 'GET':
        return render(request, 'expenses/edit-expense.html', context)

    amount = request.POST.get('amount')
    description = request.POST.get('description')
    category = request.POST.get('category')
    date_str = request.POST.get('expense_date')

    if not amount or not description:
        messages.error(request, 'Amount and description are required')
        return render(request, 'expenses/edit-expense.html', context)

    try:
        expense_date = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        messages.error(request, 'Invalid date format')
        return render(request, 'expenses/edit-expense.html', context)

    expense.amount = amount
    expense.description = description
    expense.category = category
    expense.date = expense_date
    expense.save()

    messages.success(request, 'Expense updated successfully')
    return redirect('expenses')


@login_required(login_url='/authentication/login')
def delete_expense(request, id):
    expense = Expense.objects.get(pk=id)
    expense.delete()
    messages.success(request, 'Expense removed')
    return redirect('expenses')


@login_required(login_url='/authentication/login')
def quick_add_expense(request):
    if request.method != 'POST':
        return redirect('expenses')

    quick_text = request.POST.get('quick_text', '').strip()
    if not quick_text:
        messages.error(request, 'Please enter a sentence describing the expense.')
        return redirect('expenses')

    parsed = parse_quick_add_text(quick_text)
    if parsed.amount is None:
        messages.error(request, 'Could not detect an amount in your sentence.')
        return redirect('expenses')

    description = parsed.description or quick_text

    prediction = ml_predict_category(description)
    category = prediction.get('final_prediction') if prediction else 'Uncategorized'

    Expense.objects.create(
        owner=request.user,
        amount=parsed.amount,
        date=parsed.date,
        category=category,
        description=description
    )

    messages.success(
        request,
        f'Quick expense added: {description} - {parsed.amount} ({category}) on {parsed.date}'
    )
    return redirect('expenses')


@login_required(login_url='/authentication/login')
def search_expenses(request):
    if request.method != 'POST':
        return JsonResponse([], safe=False)

    search_str = json.loads(request.body).get('searchText', '').strip()
    if not search_str:
        return JsonResponse([], safe=False)

    expenses = Expense.objects.filter(
        Q(amount__istartswith=search_str) |
        Q(category__icontains=search_str) |
        Q(description__icontains=search_str) |
        Q(date__icontains=search_str),
        owner=request.user
    )

    data = expenses.values('amount', 'category', 'description', 'date')
    return JsonResponse(list(data), safe=False)


@login_required(login_url='/authentication/login')
def expense_category_summary(request):
    today = date.today()
    six_months_ago = today - datetime.timedelta(days=30 * 6)
    expenses = Expense.objects.filter(owner=request.user, date__gte=six_months_ago, date__lte=today)

    category_totals = {}
    for category in set(exp.category for exp in expenses):
        category_totals[category] = sum(exp.amount for exp in expenses.filter(category=category))

    return JsonResponse({'expense_category_data': category_totals}, safe=False)


@login_required(login_url='/authentication/login')
def stats_view(request):
    return render(request, 'expenses/stats.html')


@login_required(login_url='/authentication/login')
def insights_view(request):
    forecasts = forecast_monthly_expenses(request.user, months_ahead=3)
    anomalies = detect_anomalies(request.user)
    return render(
        request,
        'expenses/insights.html',
        {
            'forecasts': forecasts,
            'anomalies': anomalies,
            'has_forecast': bool(forecasts),
            'has_anomalies': bool(anomalies),
        }
    )


@login_required(login_url='/authentication/login')
def set_expense_limit(request):
    if request.method == "POST":
        daily_limit = request.POST.get('daily_expense_limit')
        limit_obj, created = ExpenseLimit.objects.get_or_create(owner=request.user)
        limit_obj.daily_expense_limit = daily_limit
        limit_obj.save()
        messages.success(request, "Daily Expense Limit Updated Successfully!")
    return HttpResponseRedirect('/preferences/')


@login_required(login_url='/authentication/login')
def upload_receipt(request):
    """Handle receipt image upload and extract expense data via OCR."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST method required'}, status=405)
    
    if 'receipt_image' not in request.FILES:
        return JsonResponse({'error': 'No image file provided'}, status=400)
    
    image_file = request.FILES['receipt_image']
    
    # Validate file type
    if not image_file.content_type.startswith('image/'):
        return JsonResponse({'error': 'File must be an image'}, status=400)
    
    # Save to temporary file
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix='.jpg') as tmp_file:
            for chunk in image_file.chunks():
                tmp_file.write(chunk)
            tmp_path = tmp_file.name
        
        # Extract data using OCR
        extracted_data = extract_receipt_data(tmp_path)
        
        # Clean up temp file
        os.unlink(tmp_path)
        
        if 'error' in extracted_data:
            return JsonResponse(extracted_data, status=400)
        
        # Get category prediction if description is available
        category_prediction = None
        if extracted_data.get('description'):
            pred_result = ml_predict_category(extracted_data['description'])
            if pred_result:
                category_prediction = pred_result.get('final_prediction')
        
        extracted_data['category'] = category_prediction
        
        return JsonResponse(extracted_data, status=200)
        
    except Exception as e:
        return JsonResponse({'error': f'Processing failed: {str(e)}'}, status=500)
