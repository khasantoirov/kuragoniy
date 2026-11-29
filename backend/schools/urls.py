from django.urls import path
from rest_framework.routers import DefaultRouter

from . import monthly_report, offers, views

router = DefaultRouter()
router.register('', views.SchoolViewSet, basename='school')

# Fixed paths first — the router's detail route would otherwise swallow
# "unlinked" etc. as a school pk.
urlpatterns = [
    path('unlinked/', views.UnlinkedView.as_view(), name='schools-unlinked'),
    path('licenses/', views.LicensesView.as_view(), name='schools-licenses'),
    # obuna tariflari and the contract template (schools/offers.py)
    path('offers/', offers.OffersView.as_view(), name='schools-offers'),
    path('offers/contract/', offers.ContractView.as_view(), name='schools-offers-contract'),
    path('licenses/enforce/', views.LicenseEnforceView.as_view(), name='schools-licenses-enforce'),
    path('licenses/<int:pk>/', views.LicenseView.as_view(), name='schools-license'),
    path('link/', views.LinkView.as_view(), name='schools-link'),
    path('directory/', views.DirectoryView.as_view(), name='schools-directory'),
    path('years/', views.AcademicYearsView.as_view(), name='schools-years'),
    path('years/<int:pk>/', views.AcademicYearView.as_view(), name='schools-year'),
    path('years/<int:pk>/rollover/', views.AcademicYearRolloverView.as_view(), name='schools-year-rollover'),
    path('stats/mine/', views.StatsMineView.as_view(), name='schools-stats-mine'),
    # Rahbarga oylik hisobot (schools/monthly_report.py)
    path('monthly-report/', monthly_report.MonthlyReportView.as_view(), name='schools-monthly-report'),
    path('classes/<int:class_id>/teacher/', views.ClassTeacherView.as_view(), name='schools-class-teacher'),
    path('teacher-moves/<int:pk>/undo/', views.TeacherMoveUndoView.as_view(), name='schools-teacher-move-undo'),
    path('stats/overview/', views.StatsOverviewView.as_view(), name='schools-stats-overview'),
    path('stats/classes/', views.StatsClassesView.as_view(), name='schools-stats-classes'),
    path('stats/attention/', views.StatsAttentionView.as_view(), name='schools-stats-attention'),
    path('stats/school/<str:school_id>/', views.StatsSchoolView.as_view(), name='schools-stats-school'),
    *router.urls,
]
