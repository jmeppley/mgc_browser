import re

from django.urls import reverse
from django.utils.safestring import mark_safe
from django.utils.html import format_html

from django_tables2 import Column, Table, LinkColumn
from django_tables2.utils import Accessor

from .models import ClusterRep, Contig, Gene, Abundance, Sample

class ContigTable(Table):
    sample = LinkColumn(
        "genes:sample_detail",
        args=[Accessor("sample_id")],
        verbose_name='Sample',
        text=lambda record: record.sample_name
    )
    contig = LinkColumn(
        "genes:contig_detail",
        args=[Accessor("pk")],
        verbose_name='Contig',
        text=lambda record: record.contig_num
    )
    length = Column(verbose_name='Length (bp)')
    gc = Column(verbose_name='GC')
    gene_count = Column(verbose_name='Gene Count')
    cov_per_bil = Column(verbose_name='Abundance (per bn reads)')

    class Meta:
        model = Contig
        sequence = ['sample', 'contig', 'length', 'gene_count',  'gc',
                     'cov_per_bil', ]
        exclude = ['id', 'coverage',]

class SampleTable(Table):
    sample = LinkColumn(
        "genes:sample_detail",
        args=[Accessor("pk")],
        verbose_name='Sample',
        text=lambda record: record.sample
    )

    class Meta:
        model = Sample
        exclude = ['id']

class GeneTable(Table):
    """ tables of genes in a contig """
    def get_og_link(value):
        """
        return link to clusterreps filtered to this OG
          EG:
              http://localhost:8080/genes/reps/?egg_og__iexact=28N8K
        """
        return reverse("genes:reps") + f"?egg_og__iexact={value}"

    """ Genes in a contig """
    gene = LinkColumn(
        "genes:rep_detail",
        args=[Accessor("cluster_rep_id")],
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
        orderable=False,
        verbose_name="KEGG",
    )
    egg_og = Column(
        accessor="cluster_rep__egg_og",
        verbose_name="EggNOG og",
        linkify=get_og_link,
    )
    egg_desc = Column(
        accessor="cluster_rep__egg_desc",
        verbose_name="EggNOG Description"
    )
    cluster_rep__taxon = Column(
        accessor='cluster_rep__lineage',
        verbose_name='GTDB Lineage',
        orderable=False,
    )

    """
    def render_contig_loc(self, value, record):
        return format_html("{} to {}", value, record.contig_end)
    """

    def render_kegg_kos(self, value, record):
        return render_kegg_kos(value, record.cluster_rep)

    def render_cluster_rep__taxon(self, value, record):
        return "; ".join(
            taxon.strip()[3:]
            for taxon
            in record.cluster_rep.lineage.split(';')
        )

    class Meta:
        model = Gene
        sequence = ['gene', 'contig_start', 'contig_end', 'contig_frame', 'gc']
        exclude = ['contig', 'cluster_rep', 'id']

class RepGeneTable(Table):
    """ Table of genes in a cluster """
    sample = LinkColumn(
        "genes:sample_detail",
        args=[Accessor("contig__sample__pk")],
        text=lambda record: record.contig.sample_name,
        verbose_name="Sample",
    )
    contig = LinkColumn(
        "genes:contig_detail",
        args=[Accessor("contig__pk")],
        text=lambda record: record.contig.contig_num,
        verbose_name="Contig",
    )
    contig_frame = Column(verbose_name='Strand')
    gc = Column(verbose_name='GC')
    gene_no = Column(verbose_name='Gene #')
    coverage = Column(
        accessor="contig__coverage",
        verbose_name="Contig Coverage per 1e6 reads",
    )
    contig_length = Column(
        accessor="contig__length",
        verbose_name="Contig Length",
    )

    class Meta:
        model = Gene
        sequence = ['sample', 'contig', 'gc', 'gene_no', 'contig_start', 'contig_end', 'contig_frame', 'contig_length', 'coverage']
        exclude = ['id', 'gene', 'cluster_rep']


RANK_LOOKUP = {
    's': 'species',
    'g': 'genus',
    'f': 'family',
    'o': 'order',
    'c': 'class',
    'p': 'phylum',
    'd': 'domain',
}
def get_tax_link(rank_abbr, taxon):
    rank = RANK_LOOKUP[rank_abbr]
    return reverse("genes:reps") + f"?taxon__tax_{rank}__iexact={taxon}"

def get_path_link(value):
    return reverse("genes:ko_path_detail", args=[value,])

def render_kegg_kos(value, record):
    return record.kegg_kos_html
    #return mark_safe(record.kegg_kos_html)

class SampleRepsAbundTable(Table):
    cluster_rep = LinkColumn(
        "genes:rep_detail",
        args=[Accessor("cluster_rep_id")],
        verbose_name="Gene Cluster",
        text=lambda record: record.cluster_rep.rep
    )
    n_samples = Column(
        verbose_name="# Samples",
        accessor='cluster_rep__n_samples',
        orderable=False,
    )
    n_genes = Column(
        verbose_name="Cluster Size",
        accessor='cluster_rep__n_genes',
        orderable=False,
    )

    class Meta:
        model = Abundance
        sequence = ['cluster_rep', 'abundance', 'n_samples',
                    'n_genes']
        exclude = ['sample', 'id']

class ClusterRepTable(Table):
    def get_og_link(value):
        """
        return link to clusterreps filtered to this OG
          EG:
              http://localhost:8080/genes/reps/?egg_og__iexact=28N8K
        """
        return reverse("genes:reps") + f"?egg_og__iexact={value}"

    rep = LinkColumn(
                "genes:rep_detail",
                args=[Accessor("pk")],
                verbose_name='Gene Cluster',
    )
    mean_cov = Column(verbose_name='Mean Coverage',orderable=False)
    n_genes = Column(verbose_name='Member Gene Count',orderable=False)
    n_samples = Column(verbose_name='Sample Count',orderable=False)

    egg_og = Column(verbose_name='EggNOG root OG', linkify=get_og_link)
    egg_desc = Column(verbose_name='EggNOG description')
    kegg_kos = Column(verbose_name='KEGG ko(s)',orderable=False)
    kegg_paths = Column(verbose_name='KEGG pathways',orderable=False)
    lineage = Column(verbose_name='GTDB Lineage',orderable=False)
    tax_hit_score = Column(verbose_name='GTDB hit score')

    def value_kegg_paths(self, value, record):
        return value

    def render_kegg_paths(self, value, record):
        paths_names_urls = (
            (p.path, p.desc, get_path_link(p.id))
            for k in record.kegg_ko_set.all()
            for p in k.keggpathway_set.all()
        )
        return mark_safe("; ".join(
            f'{n} (<a href="{u}">{p}</a>)'
            for p, n, u in paths_names_urls
        ))

    def value_lineage(self, value, record):
        return "; ".join(
            taxon
            for rank_abbr, taxon
            in (r_t.strip().split("__", 1) for r_t in value.split(';'))
        )

    def render_lineage(self, value, record):
        taxa_ranks_urls = (
            (taxon, rank_abbr, get_tax_link(rank_abbr, taxon))
            for rank_abbr, taxon
            in (r_t.strip().split("__", 1) for r_t in value.split(';'))
        )
        return mark_safe("; ".join(
            f'<a href="{u}">{t}</a>'
            for t, r, u in taxa_ranks_urls
        ))

    def value_kegg_kos(self, value, record):
        return value

    def render_kegg_kos(self, value, record):
        return render_kegg_kos(value, record)

    class Meta:
        model = ClusterRep
        sequence = ['rep', 'mean_cov', 'n_samples', 'n_genes', 'egg_og', 'egg_desc', 'kegg_kos', 'kegg_paths', 'lineage', 'tax_hit_score']
        exclude = ['taxon', 'id',]
