from django.utils.html import format_html

from django_tables2 import Column, Table, LinkColumn
from django_tables2.utils import Accessor

from .models import ClusterRep, Contig, Gene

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

class GeneTable(Table):
    gene = LinkColumn(
        "genes:rep_detail",
        args=[Accessor("cluster_rep__rep")],
        text=lambda record: f"Gene {record.gene_no}",
        verbose_name="",
    )
    """
    contig_loc = Column(accessor='contig_start', 
                        verbose_name='Contig location')
                        """
    contig_frame = Column(verbose_name='Strand')
    gc = Column(verbose_name='GC')
    kegg_kos = Column(
        accessor="cluster_rep__kegg_kos",
        verbose_name="KEGG"
    )
    egg_og = Column(
        accessor="cluster_rep__egg_og",
        verbose_name="EggNOG og",
    )
    egg_desc = Column(
        accessor="cluster_rep__egg_desc",
        verbose_name="EggNOG Description"
    )

    """
    def render_contig_loc(self, value, record):
        return format_html("{} to {}", value, record.contig_end)
    """

    class Meta:
        model = Gene
        sequence = ['gene', 'contig_start', 'contig_end', 'contig_frame', 'gc']
        exclude = ['contig', 'cluster_rep']
        #sequence = ['gene', 'contig_loc', 'contig_frame', 'gc']
        #exclude = ['contig', 'contig_start', 'contig_end', 'cluster_rep']

class RepGeneTable(Table):
    contig = LinkColumn(
        "genes:contig_detail",
        args=[Accessor("contig__pk")],
        text=lambda record: record.contig.pk,
        verbose_name="",
    )
    contig_frame = Column(verbose_name='Strand')
    gc = Column(verbose_name='GC')

    class Meta:
        model = Gene
        sequence = ['contig', 'contig_start', 'contig_end', 'contig_frame', 'gc']
        exclude = ['gene', 'cluster_rep']

class ClusterRepTable(Table):
    rep = LinkColumn(
                "genes:rep_detail",
                args=[Accessor("pk")],
                verbose_name='Gene Cluster',
    )
    egg_og = Column(verbose_name='EggNOG root OG')
    egg_desc = Column(verbose_name='EggNOG description')
    kegg_kos = Column(verbose_name='KEGG ko(s)')
    kegg_paths = Column(verbose_name='KEGG pathways')

    class Meta:
        model = ClusterRep
        sequence = ['rep', 'egg_og', 'egg_desc', 'kegg_kos', 'kegg_paths']
