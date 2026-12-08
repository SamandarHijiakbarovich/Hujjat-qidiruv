from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("api/qidiruv/", views.search_api, name="search"),
    path("api/hujjatlar/", views.document_list, name="document_list"),
    path("api/hujjatlar/yuklash/", views.document_upload, name="document_upload"),
    path("api/hujjatlar/<int:pk>/ochirish/", views.document_delete, name="document_delete"),
    path("api/hujjatlar/<int:pk>/qayta-indekslash/", views.document_reindex, name="document_reindex"),
    path("hujjatlar/<int:pk>/fayl/", views.document_file, name="document_file"),
]
