BEGIN;
INSERT INTO "mgc_contig" ("contig", "length", "coverage", "gc", "cov_per_bil", "gene_count") 
     SELECT "contig", "length", "coverage", "gc", "cov_per_bil", "gene_count" 
     FROM "contig_data";
DROP TABLE "contig_data";
INSERT INTO "mgc_gene" ("gene", "gc", "cluster_rep", "contig_start", "contig_end", "contig_frame", "contig_id") 
     SELECT "gene", "gc", "cluster_rep", "contig_start", "contig_end", "contig_frame", "contig" 
     FROM "gene_data";
DROP TABLE "gene_data";
UPDATE mgc_gene SET egg_og=og.annot FROM mgc_gene mg INNER JOIN gene_fams_EN_root_og og ON mg.gene=og.gene;
UPDATE mgc_gene SET egg_desc=og.annot FROM mgc_gene mg INNER JOIN gene_fams_EN_Description og ON mg.gene=og.gene;
UPDATE mgc_gene SET kegg_ko_id=og.annot FROM mgc_gene mg INNER JOIN gene_fams_KEGG og ON mg.gene=og.gene;
COMMIT;
