# This is modified from an auto-generated Django model module.
import re

from django.db import models

class Contig(models.Model):
    contig = models.TextField(unique=True, blank=False, null=False, primary_key=True)
    length = models.IntegerField(blank=False, null=False)
    coverage = models.FloatField(blank=True, null=True)
    gc = models.FloatField(blank=False, null=False)
    cov_per_bil = models.FloatField(blank=True, null=True)
    gene_count = models.IntegerField(blank=True, null=True)

    class Meta:
        db_table = 'mgc_contig'

class KeggKO(models.Model):
    ko = models.TextField(unique=True, blank=False, null=False,
                          primary_key=True)
    name = models.TextField(blank=True, null=True)
    desc = models.TextField(blank=True, null=True)
    
    def __str__(self):
        return self.ko

    class Meta:
        db_table = 'mgc_kegg_ko'

class KeggPathway(models.Model):
    path = models.TextField(unique=True, blank=False, null=False,
                            primary_key=True)
    desc = models.TextField()
    kos = models.ManyToManyField(KeggKO)
    @property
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

class ClusterRep(models.Model):
    """ All annotations are from cluster reps """
    rep = models.TextField(unique=True, primary_key=True, blank=False,
                            null=False)
    egg_og = models.TextField(blank=True, null=True)
    egg_desc = models.TextField(blank=True, null=True)
    kegg_ko_set = models.ManyToManyField(KeggKO)
    @property
    def kegg_kos(self):
        return ";".join((str(k) for k in self.kegg_ko_set.all()))
    @property
    def kegg_paths(self):
        return "; ".join(
            set(
                f"{p.desc} ({p.pk})"
                for k in self.kegg_ko_set.all()
                for p in k.keggpathway_set.all()
            )
        )

    class Meta:
        db_table = 'mgc_cluster_rep'


class Gene(models.Model):
    gene = models.TextField(unique=True, blank=False, null=False, primary_key=True)
    gc = models.FloatField(blank=False, null=False)
    cluster_rep = models.ForeignKey(ClusterRep,
                                    to_field='rep',
                                    on_delete=models.CASCADE,
                                   )
    contig = models.ForeignKey(Contig, 
                               on_delete=models.CASCADE, 
                               to_field='contig',
                              )
    contig_start = models.IntegerField(blank=False, null=False)
    contig_end = models.IntegerField(blank=False, null=False)
    contig_frame = models.IntegerField(blank=False, null=False)

    @property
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

    @property
    def gene_no(self):
        try:
            return self._gene_no
        except AttributeError:
            self._gene_no = int(re.search(r'_(\d+)$', self.gene).group(1))
            return self._gene_no

    class Meta:
        db_table = 'mgc_gene'
