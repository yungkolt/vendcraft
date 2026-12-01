-- Separate database for integration tests, so `make test-integration` never touches dev data.
CREATE DATABASE vendcraft_test OWNER vendcraft;
