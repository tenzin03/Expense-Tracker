from django.shortcuts import render, redirect, HttpResponseRedirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Sum

from .forms import User_Profile
from userincome.models import Source
from expenses.models import Expense
from userpreferences.models import UserPreference


@login_required(login_url='/authentication/login/')
def userprofile(request):
    sources = Source.objects.filter(owner=request.user)
    expense_qs = Expense.objects.filter(owner=request.user)
    expense_count = expense_qs.count()
    total_expense_amount = expense_qs.aggregate(total=Sum('amount'))['total'] or 0

    preference = UserPreference.objects.filter(user=request.user).first()
    currency = preference.currency if preference else 'Not set'

    if request.method == "POST":
        form = User_Profile(data=request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile Updated Successfully!!')
            return redirect('userprofile')
    else:
        form = User_Profile(instance=request.user)

    context = {
        'form': form,
        'sources': sources,
        'source_count': sources.count(),
        'expense_count': expense_count,
        'total_expense_amount': total_expense_amount,
        'currency': currency,
    }
    return render(request, 'userprofile/profile.html', context)


@login_required(login_url='/authentication/login/')
def addSource(request):
    if request.method == "POST":
        new_source = request.POST.get('Source', '').strip()

        if not new_source:
            messages.warning(request, "Source name cannot be empty")
            return redirect('userprofile')

        if Source.objects.filter(name=new_source, owner=request.user).exists():
            messages.warning(request, "Income source already exists")
            return redirect('userprofile')

        Source.objects.create(name=new_source, owner=request.user)
        messages.success(request, 'Source added successfully')

    return redirect('userprofile')


@login_required(login_url='/authentication/login/')
def deleteSource(request, id):
    Source.objects.filter(pk=id, owner=request.user).delete()
    messages.success(request, "Source deleted successfully")
    return redirect('userprofile')