from django.urls import path

from . import views

urlpatterns = [
    path('', views.ObservationsView.as_view(), name='observations'),
    path('criteria/', views.CriteriaView.as_view(), name='observation-criteria'),
    path('teachers/', views.TeachersView.as_view(), name='observation-teachers'),
    path('<int:pk>/', views.ObservationView.as_view(), name='observation'),
    path('<int:pk>/reply/', views.ReplyView.as_view(), name='observation-reply'),
]
