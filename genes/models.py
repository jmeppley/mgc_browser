import re
from functools import cached_property

import numpy

from django.db import models
from django.urls import reverse
from django.utils.safestring import mark_safe

class Sample(models.Model):
    sample = models.CharField(max_length=30, unique=True, blank=False,
                              null=False)
    depth = models.IntegerField(blank=False, null=False)
    cruise = models.IntegerField(blank=False, null=False)
    date = models.DateField(blank=False, null=False)
    filter_size = models.TextField(blank=False, null=False)
    alkalinity = models.FloatField(blank=True, null=True)
    chlorophyll = models.FloatField(blank=True, null=True)
    diss_inorg_carb = models.FloatField(blank=True, null=True)
    diss_oxygen = models.FloatField(blank=True, null=True)
    phosphate = models.FloatField(blank=True, null=True)
    salinity = models.FloatField(blank=True, null=True)
    temp = models.FloatField(blank=True, null=True)
    tot_part_carb = models.FloatField(blank=True, null=True)

    @cached_property
    def size_fraction(self):
        return "Cellular" if self.sample.startswith('HSD00') else "Viral"

    class Meta:
        db_table = 'mgc_sample'


contig_num_rexp = re.compile(r'_(c\d+)$')
class Contig(models.Model):
    contig = models.CharField(max_length=35, unique=True, blank=False,
                              null=False)
    length = models.IntegerField(blank=False, null=False)
    coverage = models.FloatField(blank=True, null=True)
    gc = models.FloatField(blank=False, null=False)
    cov_per_bil = models.FloatField(blank=True, null=True)
    gene_count = models.IntegerField(blank=True, null=True)
    sample = models.ForeignKey(Sample,
                               on_delete=models.CASCADE,
                               null=True,
                              )
    @cached_property
    def contig_num(self):
        return contig_num_rexp.search(self.contig).group(1)

    @cached_property
    def sample_name(self):
        return self.sample.sample

    class Meta:
        db_table = 'mgc_contig'

class KeggKO(models.Model):
    ko = models.CharField(max_length=6, unique=True, blank=False, null=False)
    name = models.TextField(blank=True, null=True)
    desc = models.TextField(blank=True, null=True)

    @cached_property
    def url(self):
        return reverse("genes:ko_detail", args=[self.id,])

    def __str__(self):
        return self.ko

    class Meta:
        db_table = 'mgc_kegg_ko'

class KeggPathway(models.Model):
    path = models.CharField(max_length=10, unique=True, blank=False,
                            null=False)
    desc = models.TextField()
    kos = models.ManyToManyField(KeggKO)

    @cached_property
    def cluster_reps(self):
        return list(
            set(
                r
                for k in self.kos.all()
                for r in k.clusterrep_set.all()
            )
        )

    class Meta:
        ordering = ["path"]
        db_table = 'mgc_kegg_path'

class Taxon(models.Model):
    tax_species = models.CharField(max_length=75, unique=False, blank=True,
                                   null=True)
    tax_genus = models.CharField(max_length=70, unique=False, blank=True,
                                 null=True)
    tax_family = models.CharField(max_length=70, unique=False, blank=True,
                                  null=True)
    tax_order = models.CharField(max_length=55, unique=False, blank=True,
                                 null=True)
    tax_class = models.CharField(max_length=55, unique=False, blank=True,
                                 null=True)
    tax_phylum = models.CharField(max_length=30, unique=False, blank=True,
                                  null=True)
    tax_domain = models.CharField(max_length=10, unique=False, blank=True,
                                  null=True)


    @cached_property
    def lineage(self):
        """ A simple name for this taxon """
        lineage = "; ".join(
            [
                f"{rank_abbr}__{taxon}"
                for rank_abbr, taxon
                in reversed([
                    ('s', self.tax_species),
                    ('g', self.tax_genus),
                    ('f', self.tax_family),
                    ('o', self.tax_order),
                    ('c', self.tax_class),
                    ('p', self.tax_phylum),
                    ('d', self.tax_domain),
                ])
                if taxon is not None
            ]
        )
        return lineage

    @cached_property
    def tax_name(self):
        """ A simple name for this taxon """
        for taxon in [
            self.tax_species,
            self.tax_genus,
            self.tax_family,
            self.tax_order,
            self.tax_class,
            self.tax_phylum,
            self.tax_domain,
        ]:
            if taxon is not None:
                return taxon
        return None

    class Meta:
        db_table = 'mgc_taxon'

class ClusterRep(models.Model):
    """ All annotations are from cluster reps """
    rep = models.CharField(max_length=40, unique=True, blank=False, null=False)
    egg_og = models.CharField(max_length=10, unique=False, blank=True,
                              null=True)
    egg_desc = models.TextField(unique=False, blank=True,
                                null=True)
    kegg_ko_set = models.ManyToManyField(KeggKO)
    taxon = models.ForeignKey(Taxon,
                              on_delete=models.CASCADE,
                              null=True,
                             )
    tax_hit_score = models.FloatField(blank=True, null=True)

    @cached_property
    def n_genes(self):
        return len(self.gene_set.all())

    @cached_property
    def n_samples(self):
        return len(self.abundance_set.all())

    @cached_property
    def abundance(self):
        """ a tuple of the sample count and mean coverage """
        n_samples = 0
        cov_tot = 0
        for abundance in self.abundance_set.all():
            n_samples += 1
            cov_tot += abundance.abundance
        if n_samples == 0:
            return 0, 0
        return (n_samples, cov_tot / n_samples)

    @property
    def mean_cov(self):
        return numpy.round(self.abundance[1], 2)

    @cached_property
    def kegg_kos(self):
        return ";".join((str(k) for k in self.kegg_ko_set.all()))

    @cached_property
    def kegg_kos_html(self):
        return mark_safe(
            ";".join(
                f'<a href="{k.url}">{k.ko}</a>'
                for k in self.kegg_ko_set.all()
            )
        )

    @cached_property
    def kegg_paths(self):
        return "; ".join(
            set(
                f"{p.desc} ({p.pk})"
                for k in self.kegg_ko_set.all()
                for p in k.keggpathway_set.all()
            )
        )

    @cached_property
    def lineage(self):
        """ Return the rep's taxon's lineage """
        return self.taxon.lineage

    class Meta:
        db_table = 'mgc_cluster_rep'



class Gene(models.Model):
    gene = models.CharField(max_length=40, unique=True, blank=False, null=False)
    gc = models.FloatField(blank=False, null=False)
    cluster_rep = models.ForeignKey(ClusterRep, on_delete=models.CASCADE)
    contig = models.ForeignKey(Contig, on_delete=models.CASCADE)
    contig_start = models.IntegerField(blank=False, null=False)
    contig_end = models.IntegerField(blank=False, null=False)
    contig_frame = models.IntegerField(blank=False, null=False)

    @cached_property
    def annots(self):
        try:
            return self._annots
        except AttributeError:
            self._annots = [
                (a, v)
                for a, v
                in (
                    (a, self.__getattribute__(a))
                    for a in ['egg_og', 'egg_desc', 'kegg_ko']
                )
                if v is not None
            ]
            return self._annots

    @cached_property
    def gene_no(self):
        try:
            return self._gene_no
        except AttributeError:
            self._gene_no = int(re.search(r'_(\d+)$', self.gene).group(1))
            return self._gene_no

    class Meta:
        db_table = 'mgc_gene'

class Abundance(models.Model):
    cluster_rep = models.ForeignKey(ClusterRep, on_delete=models.CASCADE)
    sample = models.ForeignKey(Sample, on_delete=models.CASCADE)
    abundance = models.FloatField(blank=False, null=False)
    
    class Meta:
        db_table = 'mgc_abundance'
    
