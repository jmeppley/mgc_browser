CREATE TABLE IF NOT EXISTS "mgc_contig_temp" (
    "contig" text NOT NULL PRIMARY KEY, 
    "length" integer NOT NULL, 
    "coverage" real NULL, 
    "gc" real NOT NULL,
    "cov_per_bil" real NULL, 
    "gene_count" integer NULL
);


INSERT INTO "mgc_contig_temp" ("contig", "length", "coverage", "gc", "cov_per_bil", "gene_count") 
     SELECT "contig", "length", "coverage", "gc", "cov_per_bil", "gene_count"
     FROM "mgc_contig";

DELETE FROM mgc_contig;
