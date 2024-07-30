CREATE TABLE IF NOT EXISTS "mgc_kegg_ko_temp" (
   "ko" text NOT NULL PRIMARY KEY, "desc" text NULL, "name" text NULL
);


INSERT INTO "mgc_kegg_ko_temp" (
    "ko", "desc", "name" 
    ) 
     SELECT "ko", "desc", "name"
     FROM "mgc_kegg_ko";

DELETE FROM mgc_kegg_ko;

CREATE TABLE IF NOT EXISTS "mgc_kegg_path_temp" (
    "path" text NOT NULL PRIMARY KEY, "desc" text NOT NULL
);

INSERT INTO "mgc_kegg_path_temp" (
    "path", "desc"
    ) 
     SELECT "path", "desc"
     FROM "mgc_kegg_path";

DELETE FROM mgc_kegg_path;

CREATE TABLE IF NOT EXISTS "mgc_kegg_path_kos_temp" (
    "keggpathway_id" text NOT NULL,
    "keggko_id" text NOT NULL
);

INSERT INTO "mgc_kegg_path_kos_temp" (
    "keggpathway_id", "keggko_id"
    ) 
     SELECT "keggpathway_id", "keggko_id"
     FROM "mgc_kegg_path_kos";

DELETE FROM mgc_kegg_path_kos;
