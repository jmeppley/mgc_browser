BEGIN;
UPDATE mgc_gene SET kegg_ko_id = (SELECT annot from gene_fams_KEGG where gene_fams_KEGG.gene = mgc_gene.gene);
UPDATE mgc_gene SET egg_desc = (SELECT annot from gene_fams_EN_Description where gene_fams_EN_Description.gene = mgc_gene.gene);
UPDATE mgc_gene SET egg_og = (SELECT annot from gene_fams_EN_root_og where gene_fams_EN_root_og.gene = mgc_gene.gene);
COMMIT;
