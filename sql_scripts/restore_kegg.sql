INSERT INTO "mgc_kegg_ko" (
    "ko", "desc", "name" 
    ) 
     SELECT "ko", "desc", "name"
     FROM "mgc_kegg_ko_temp";
        
DROP TABLE mgc_kegg_ko_temp;

INSERT INTO "mgc_kegg_path" (
    "path", "desc"
    ) 
     SELECT "path", "desc"
     FROM "mgc_kegg_path_temp";

DROP TABLE mgc_kegg_path_temp;
