-- Create the test database on container init
-- This runs automatically via docker-entrypoint-initdb.d
CREATE DATABASE opd_test OWNER opd_user;
