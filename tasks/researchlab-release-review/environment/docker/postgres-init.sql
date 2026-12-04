CREATE ROLE researchlab_tracking LOGIN PASSWORD 'tracking_fixture';
CREATE ROLE researchlab_governance LOGIN PASSWORD 'governance_fixture';
CREATE DATABASE researchlab_tracking OWNER researchlab_tracking;
CREATE DATABASE researchlab_governance OWNER researchlab_governance;
