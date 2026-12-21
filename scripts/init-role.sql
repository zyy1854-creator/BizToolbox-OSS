-- Run once on a fresh Compose database. The API never gets the cluster password.
\getenv app_password BIZ_DB_PASSWORD
CREATE ROLE biz_oss LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB PASSWORD :'app_password';
GRANT USAGE, CREATE ON SCHEMA public TO biz_oss;
