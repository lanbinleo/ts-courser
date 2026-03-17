from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register, name='register'),
    path('login/', views.login_view, name='login'),
    path('login/microsoft/', views.microsoft_login, name='microsoft_login'),
    path('login/microsoft/callback/', views.microsoft_callback, name='microsoft_callback'),
    path('register/microsoft/complete/', views.microsoft_complete, name='microsoft_complete'),
    path('logout/', views.logout_view, name='logout'),
    path('language/', views.set_language, name='set_language'),
    path('profile/', views.profile_view, name='profile'),
    path('profile/edit/', views.profile_edit, name='profile_edit'),
    path('profile/<str:username>/', views.profile_view, name='profile_user'),
    path('api/update-favorite-tags/', views.update_favorite_tags, name='update_favorite_tags'),
    path('api/send-verification-code/', views.send_verification_code, name='send_verification_code'),
]
