BEGIN;
INSERT INTO "mgc_contig" ("contig", "length", "coverage", "gc", "cov_per_bil", "gene_count") 
     SELECT "contig", "length", "coverage", "gc", "cov_per_bil", "gene_count" 
     FROM "contig_data";
DROP TABLE "contig_data";
COMMIT;

BEGIN;
INSERT INTO "mgc_gene" ("gene", "gc", "cluster_rep_id", "contig_start", "contig_end", "contig_frame", "contig_id") 
     SELECT "gene", "gc", "cluster_rep", "contig_start", "contig_end", "contig_frame", "contig" 
     FROM "gene_data";
DROP TABLE "gene_data";
COMMIT;
