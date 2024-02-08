from django_tables2 import Column, Table

from .models import ClusterRep


class ClusterRepTable(Table):
    kegg_kos = Column(accessor='kegg_kos', verbose_name='KEGG ko(s)')
    egg_og = Column(accessor='egg_og', verbose_name='EggNOG root OG')
    egg_desc = Column(accessor='egg_desc', verbose_name='EggNOG description')

    class Meta:
        model = ClusterRep
