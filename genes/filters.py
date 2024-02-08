import django_filters

from .models import ClusterRep

class ClusterRepFilter(django_filters.FilterSet):
    class Meta:
        model = ClusterRep
        fields = ['egg_og', 'egg_desc']


