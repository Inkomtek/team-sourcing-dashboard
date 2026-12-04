from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("requests/new/", views.create_request, name="create_request"),
    path("requests/<int:pk>/price/", views.add_price, name="add_price"),
    path("requests/<int:pk>/status/", views.change_status, name="change_status"),
    path("requests/<int:pk>/edit/", views.edit_request, name="edit_request"),
    path("requests/<int:pk>/delete/", views.delete_request, name="delete_request"),
    path("requests/<int:pk>/remind/", views.remind, name="remind"),
    path("requests/<int:pk>/duplicate/", views.duplicate_request, name="duplicate_request"),
    path("prices/<int:pk>/edit/", views.edit_price, name="edit_price"),
    path("prices/<int:pk>/delete/", views.delete_price, name="delete_price"),
    path("prices/<int:pk>/choose/", views.choose_price, name="choose_price"),
    path("settings/", views.user_settings, name="settings"),
]
