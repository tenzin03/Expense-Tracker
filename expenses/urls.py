from django.urls import path
from . import views

from django.views.decorators.csrf import csrf_exempt

urlpatterns = [
    path('', views.home, name="home"),
    path('dashboard/', views.index, name="expenses"),
    path('add-expense', views.add_expense, name="add-expenses"),
    path('edit-expense/<int:id>', views.expense_edit, name="expense-edit"),
    path('expense-delete/<int:id>', views.delete_expense, name="expense-delete"),
    path('quick-add/', views.quick_add_expense, name="quick-add-expense"),
    path('search-expenses', csrf_exempt(views.search_expenses),
         name="search_expenses"),
    path('expense_category_summary', views.expense_category_summary,
         name="expense_category_summary"),
    path('stats', views.stats_view,
         name="stats"),
    path('insights', views.insights_view, name="expense-insights"),
    path('set-daily-expense-limit/',views.set_expense_limit,name="set-daily-expense-limit"),
    path('upload-receipt/', csrf_exempt(views.upload_receipt), name="upload-receipt"),

]
