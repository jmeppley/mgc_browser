from django_tables2 import Column, Table

from .models import ClusterRep


class ClusterRepTable(Table):
    egg_og = Column(accessor='egg_og', verbose_name='EggNOG root OG')

    class Meta:
        model = ClusterRep
