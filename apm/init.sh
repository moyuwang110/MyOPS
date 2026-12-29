#!/bin/bash
set -e
hash=$(printf %s "$(cat /run/app-password)" | sha256sum|cut -d' ' -f1)
clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery <<SQL
CREATE DATABASE IF NOT EXISTS myops;
CREATE TABLE IF NOT EXISTS myops.calls (
 source String DEFAULT 'MyOPS', ts DateTime64(3,'Asia/Shanghai'), trace String, kind LowCardinality(String),
 route String, target String, operation String, ms Float64, offset_ms Float64, code UInt16, failed UInt8
) ENGINE=MergeTree PARTITION BY toDate(ts) ORDER BY (kind, ts, trace) TTL toDateTime(ts)+INTERVAL 7 DAY;
CREATE USER IF NOT EXISTS myops_app IDENTIFIED WITH sha256_hash BY '$hash';
GRANT SELECT, INSERT ON myops.calls TO myops_app;
SQL
