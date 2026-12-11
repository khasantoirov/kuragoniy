from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from accounts import urls as accounts_urls
from common.protected_media import ProtectedFileView
from achievements.views import StudentBadgesView
from common.views import ModulesView, ProtectionEventView

urlpatterns = [
    path(settings.DJANGO_ADMIN_URL, admin.site.urls),
    path('api/auth/', include((accounts_urls.auth_urlpatterns, 'accounts'), namespace='auth')),
    path('api/accounts/', include((accounts_urls.account_urlpatterns, 'accounts'), namespace='accounts')),
    path('api/lessons/', include('lessons.urls')),
    path('api/journal/', include('journal.urls')),
    path('api/timetable/', include('timetable.urls')),
    path('api/library/', include('library.urls')),
    path('api/announcements/', include('announcements.urls')),
    path('api/push/', include('webpush.urls')),
    path('api/dashboard/', include('dashboard.urls')),
    path('api/search/', include('globalsearch.urls')),
    # Student portal — the only API prefix (besides auth/me/games play)
    # a student account can reach; see common/authentication.py.
    path('api/student/', include('learning.student_urls')),
    path('api/learning/', include('learning.urls')),
    path('api/games/', include('games.urls')),
    path('api/shop/', include('shop.urls')),
    path('api/notifications/', include('notifications.urls')),
    path('api/schools/', include('schools.urls')),
    path('api/training/', include('training.urls')),
    path('api/staffroom/', include('staffroom.urls')),
    path('api/help/', include('helpdesk.urls')),
    path('api/observations/', include('observations.urls')),
    path('api/parents/', include('parents.urls')),
    path('api/kits/', include('kits.urls')),
    path('api/achievements/', include('achievements.urls')),
    path('api/feed/', include('feed.urls')),
    path('api/circuits/', include('circuits.urls')),
    path('api/public/', include('website.urls')),
    path('api/student/badges/', StudentBadgesView.as_view(), name='student-badges'),
    path('api/common/modules/', ModulesView.as_view(), name='platform-modules'),
    path('api/common/protection-event/', ProtectionEventView.as_view(), name='protection-event'),
    # Lesson files, books, sheets, posters: expiring links (common/protected_media.py).
    path('api/files/<str:token>/<str:filename>', ProtectedFileView.as_view(), name='protected-file'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
