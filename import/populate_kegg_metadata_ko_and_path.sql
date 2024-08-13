CREATE TABLE IF NOT EXISTS "mgc_kegg_ko_temp" (
    "ko" text NOT NULL PRIMARY KEY, 
    "desc" text NULL,
    "name" text NULL
);
DELETE from mgc_kegg_ko_temp;
DELETE from mgc_kegg_ko;

CREATE TABLE IF NOT EXISTS "mgc_kegg_path_temp" (
    "path" text NOT NULL PRIMARY KEY,
    "desc" text NOT NULL
);
DELETE from mgc_kegg_path_temp;
DELETE from mgc_kegg_path;

.separator |
.import import/ko_name_desc.bulk mgc_kegg_ko_temp
.import import/pathway_names.bulk mgc_kegg_path_temp

INSERT INTO mgc_kegg_ko(ko, desc, name) 
SELECT ko, desc, name FROM mgc_kegg_ko_temp;
DROP TABLE mgc_kegg_ko_temp;

INSERT INTO mgc_kegg_path(path, desc) 
SELECT path, desc FROM mgc_kegg_path_temp;
DROP TABLE mgc_kegg_path_temp;
