from django_tables2 import Column, Table

from .models import ClusterRep, Contig

class ContigTable(Table):
    contig = Column(accessor='contig', verbose_name='Contig ID')
    length = Column(accessor='length', verbose_name='Length (bp)')
    gc = Column(accessor='gc', verbose_name='GC')
    gene_count = Column(accessor='gene_count',
                                  verbose_name='Gene Count')
    cov_per_bil = Column(accessor='cov_per_bil',
                                 verbose_name='Abundance (per bn reads)')

    class Meta:
        model = Contig
        exclude = ['coverage',]

class ClusterRepTable(Table):
    kegg_kos = Column(accessor='kegg_kos', verbose_name='KEGG ko(s)')
    egg_og = Column(accessor='egg_og', verbose_name='EggNOG root OG')
    egg_desc = Column(accessor='egg_desc', verbose_name='EggNOG description')

    class Meta:
        model = ClusterRep
