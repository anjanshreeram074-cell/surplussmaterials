from django.urls import path

from . import views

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
]
