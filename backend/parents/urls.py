from django.urls import path

from . import views

urlpatterns = [
    path('classes/<int:class_id>/', views.ClassCodesView.as_view(), name='parents-class'),
    path('pupils/<int:student_id>/code/', views.NewCodeView.as_view(), name='parents-new-code'),
    path('pupils/<int:student_id>/links/', views.LinksView.as_view(), name='parents-links'),
]
