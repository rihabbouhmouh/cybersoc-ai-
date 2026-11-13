// Proposed Student 3 schema. Run through graph-init; never delete existing data.
CREATE CONSTRAINT soc_demo_ip_id IF NOT EXISTS FOR (n:IP) REQUIRE (n.namespace, n.id) IS UNIQUE;
CREATE CONSTRAINT soc_demo_host_id IF NOT EXISTS FOR (n:Host) REQUIRE (n.namespace, n.id) IS UNIQUE;
CREATE CONSTRAINT soc_demo_user_id IF NOT EXISTS FOR (n:User) REQUIRE (n.namespace, n.id) IS UNIQUE;
CREATE CONSTRAINT soc_demo_alert_id IF NOT EXISTS FOR (n:Alert) REQUIRE (n.namespace, n.id) IS UNIQUE;
CREATE CONSTRAINT soc_demo_cve_id IF NOT EXISTS FOR (n:CVE) REQUIRE (n.namespace, n.id) IS UNIQUE;
CREATE CONSTRAINT soc_demo_technique_id IF NOT EXISTS FOR (n:Technique) REQUIRE (n.namespace, n.id) IS UNIQUE;
CREATE CONSTRAINT soc_demo_term_id IF NOT EXISTS FOR (n:Term) REQUIRE (n.namespace, n.id) IS UNIQUE;
CREATE CONSTRAINT soc_demo_meta_id IF NOT EXISTS FOR (n:RetrievalMeta) REQUIRE (n.namespace, n.id) IS UNIQUE;
