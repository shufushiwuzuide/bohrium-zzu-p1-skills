MERGE (n:Method {id: "n1"}) SET n.label = "12-layer encoder", n.surface_forms = "the 12-layer encoder, ENC-12";
MERGE (n:Dataset {id: "n2"}) SET n.label = "set C", n.surface_forms = "set C";
MERGE (n:Method {id: "n3"}) SET n.label = "linear baseline", n.surface_forms = "the linear baseline";
MERGE (n:Method {id: "n4"}) SET n.label = "12-layer encoder in the second paper", n.surface_forms = "A different 12-layer encoder";
MERGE (n:Dataset {id: "n5"}) SET n.label = "set D", n.surface_forms = "set D";
MATCH (a {id: "n1"}), (b {id: "n2"}) MERGE (a)-[r:EVALUATES_ON]->(b) SET r.when_retrieved = FALSE;
MATCH (a {id: "n1"}), (b {id: "n3"}) MERGE (a)-[r:OUTPERFORMS]->(b) SET r.when_retrieved = FALSE;
MATCH (a {id: "n4"}), (b {id: "n5"}) MERGE (a)-[r:TRAINED_ON]->(b) SET r.when_retrieved = FALSE;
