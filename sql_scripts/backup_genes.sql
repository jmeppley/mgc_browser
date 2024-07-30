CREATE TABLE IF NOT EXISTS "mgc_gene_temp" (
    "gene" text NOT NULL PRIMARY KEY, 
    "gc" real NOT NULL, 
    "contig_start" integer NOT NULL,
    "contig_end" integer NOT NULL,
    "contig_frame" integer NOT NULL,
    "cluster_rep_id" text NOT NULL REFERENCES "mgc_cluster_rep" ("rep") DEFERRABLE INITIALLY DEFERRED,
    "contig_id" text NOT NULL REFERENCES "mgc_contig" ("contig") DEFERRABLE INITIALLY DEFERRED
);


INSERT INTO "mgc_gene_temp" ("gene", "gc", "cluster_rep_id", "contig_start", "contig_end", "contig_frame", "contig_id") 
     SELECT "gene", "gc", "cluster_rep_id", "contig_start", "contig_end", "contig_frame", "contig_id"
     FROM "mgc_gene";

DELETE FROM mgc_gene;
