CREATE USER pykotauser PASSWORD 'test';
CREATE USER pykotaadmin PASSWORD 'test';

\i /schema.sql

INSERT INTO printers (printername)
VALUES ('beboer'), ('dugnaden'), ('ffhost'), ('ffvaar'), ('fs'),
       ('hyttestyret'), ('kollegiet'), ('printeroppmann'), ('uka'), ('velferden');
