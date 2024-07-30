
CREATE TABLE IF NOT EXISTS "mgc_cluster_rep_kegg_ko_set_temp" (
    "clusterrep_id" text NOT NULL REFERENCES "mgc_cluster_rep" ("rep") DEFERRABLE INITIALLY DEFERRED,
    "keggko_id" text NOT NULL REFERENCES "mgc_kegg_ko" ("ko") DEFERRABLE INITIALLY DEFERRED
);

INSERT INTO "mgc_cluster_rep_kegg_ko_set_temp" ("clusterrep_id", "keggko_id")
    SELECT "clusterrep_id", "keggko_id"
    FROM "mgc_cluster_rep_kegg_ko_set";

DELETE FROM mgc_cluster_rep_kegg_ko_set;
