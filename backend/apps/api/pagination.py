from rest_framework.pagination import PageNumberPagination


class DefaultPagination(PageNumberPagination):
    """Caps ``page_size`` so a client cannot request every row at once."""

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200
