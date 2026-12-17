from django.urls import path

from . import api_views, views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("browse/", views.browse_view, name="browse"),
    path("sell/", views.sell_view, name="sell"),
    path("materials/<int:pk>/", views.detail_view, name="detail"),
    path("materials/<int:pk>/edit/", views.edit_material_view, name="edit_material"),
    path("materials/<int:pk>/mark-sold/", views.mark_sold_view, name="mark_sold"),
    path("materials/<int:pk>/delete/", views.delete_material_view, name="delete_material"),
    path("my-listings/", views.my_listings_view, name="my_listings"),
    path("calculator/estimate/", views.calculator_estimate_view, name="calculator_estimate"),
    path("register/", views.register_view, name="register"),
    path("choose-role/", views.choose_role_view, name="choose_role"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("forgot-password/", views.forgot_password_view, name="password_reset"),
    path("forgot-password/sent/", views.forgot_password_done_view, name="password_reset_done"),
    path("reset/<uidb64>/<token>/", views.ResetPasswordConfirmView.as_view(), name="password_reset_confirm"),
    path("reset/complete/", views.ResetPasswordCompleteView.as_view(), name="password_reset_complete"),

    # JSON API for Next.js frontend
    path("api/health/", api_views.api_health_view, name="api_health"),
    path("api/auth/csrf/", api_views.api_csrf_view, name="api_csrf"),
    path("api/auth/me/", api_views.api_me_view, name="api_me"),
    path("api/auth/login/", api_views.api_login_view, name="api_login"),
    path("api/auth/register/", api_views.api_register_view, name="api_register"),
    path("api/auth/choose-role/", api_views.api_choose_role_view, name="api_choose_role"),
    path("api/auth/logout/", api_views.api_logout_view, name="api_logout"),
    path("api/auth/forgot-password/", api_views.api_forgot_password_view, name="api_forgot_password"),
    path("api/auth/reset-password/", api_views.api_reset_password_confirm_view, name="api_reset_password"),
    path("api/dashboard/", api_views.api_dashboard_view, name="api_dashboard"),
    path("api/materials/", api_views.api_materials_collection_view, name="api_materials"),
    path("api/materials/<int:pk>/", api_views.api_material_detail_view, name="api_material_detail"),
    path("api/materials/<int:pk>/edit/", api_views.api_material_edit_view, name="api_material_edit"),
    path("api/materials/<int:pk>/mark-sold/", api_views.api_material_mark_sold_view, name="api_material_mark_sold"),
    path("api/materials/<int:pk>/delete/", api_views.api_material_delete_view, name="api_material_delete"),
    path("api/my-listings/", api_views.api_my_listings_view, name="api_my_listings"),
    path("api/calculator/estimate/", api_views.api_calculator_estimate_view, name="api_calculator_estimate"),
]
