from django_tables2 import Column, Table, LinkColumn
from django_tables2.utils import Accessor

from .models import ClusterRep, Contig

class ContigTable(Table):
    contig = LinkColumn(
                "genes:contig_detail",
                args=[Accessor("pk")],
                verbose_name='Contig ID',
    )
    length = Column(verbose_name='Length (bp)')
    gc = Column(verbose_name='GC')
    gene_count = Column(verbose_name='Gene Count')
    cov_per_bil = Column(verbose_name='Abundance (per bn reads)')

    class Meta:
        model = Contig
        exclude = ['coverage',]

class ClusterRepTable(Table):
    rep = LinkColumn(
                "genes:rep_detail",
                args=[Accessor("pk")],
                verbose_name='Gene Cluster',
    )
    length = Column(verbose_name='Length (bp)')
    kegg_kos = Column(verbose_name='KEGG ko(s)')
    egg_og = Column(verbose_name='EggNOG root OG')
    egg_desc = Column(verbose_name='EggNOG description')

    class Meta:
        model = ClusterRep
