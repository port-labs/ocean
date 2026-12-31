
# Changelog

All notable changes to the Custom integration will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 0.6.216 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 0.6.215 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 0.6.214 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 0.6.213 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 0.6.212 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 0.6.211 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 0.6.210 (2026-12-27)


### Bug Fixes

- >-
    Fix header_link pagination for APIs such as Snowflake SQL API - resolve relative
    Link URLs against base_url (matching next_link), and fetch follow-up pages with
    GET and no request body.


## 0.6.209 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 0.6.208 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 0.6.207 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 0.6.206 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 0.6.205 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 0.6.204 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 0.6.203 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 0.6.202 (2026-12-22)


### Bug Fixes

- Fixed fetch errors (such as 403 or network failures) being treated as empty results, which could cause reconciliation to delete existing entities. Failing endpoints now mark the kind as failed and skip deletion, while data from endpoints that succeeded is still ingested.


## 0.6.201 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 0.6.200 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 0.6.199 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 0.6.198 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 0.6.197 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 0.6.196 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 0.6.195 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 0.6.194 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 0.6.193 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 0.6.192 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 0.6.191 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 0.6.190 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 0.6.189 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 0.6.188 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 0.6.187 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 0.6.186 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 0.6.185 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 0.6.184 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 0.6.183 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 0.6.182 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 0.6.181 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 0.6.180 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 0.6.179 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 0.6.178 (2026-11-19)


### Features

- Add paginationPlacement (query|body), initialOffset, and totalCountPath for offset pagination so APIs like Orca Serving Layer can page via start_at_index + limit in the POST body and stop on total_items.


## 0.6.177 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 0.6.176 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 0.6.175 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 0.6.174 (2026-11-17)


### Features

- Add paginationPlacement (query|body) for cursor pagination in the request body, and resolve relative next-link URLs against the integration base URL (including query-only and scheme-relative links).


## 0.6.173 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 0.6.172 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 0.6.171 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 0.6.170 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 0.6.169 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 0.6.168 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 0.6.167 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 0.6.166 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 0.6.165 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 0.6.164 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 0.6.163 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 0.6.162 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 0.6.161 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 0.6.160 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 0.6.159 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 0.6.158 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 0.6.157 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 0.6.156 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 0.6.155 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 0.6.154 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 0.6.153 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 0.6.152 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 0.6.151 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 0.6.150 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 0.6.149 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 0.6.148 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 0.6.147 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 0.6.146 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 0.6.145 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 0.6.144 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 0.6.143 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 0.6.142 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 0.6.141 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 0.6.140 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 0.6.139 (2026-10-07)


### Improved Documentation

- Updated integration description to Custom Ocean Integration


## 0.6.138 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 0.6.137 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 0.6.136 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 0.6.135 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 0.6.134 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 0.6.133 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 0.6.132 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 0.6.131 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 0.6.130 (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 0.6.129 (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 0.6.128 (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 0.6.127 (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 0.6.126 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 0.6.125 (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 0.6.124 (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 0.6.123 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 0.6.122 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 0.6.121 (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 0.6.120 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 0.6.119 (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 0.6.118 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 0.6.117 (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 0.6.116 (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 0.6.115 (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 0.6.114 (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 0.6.113 (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 0.6.112 (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 0.6.111 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 0.6.110 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 0.6.109 (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 0.6.108 (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 0.6.107 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 0.6.106 (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 0.6.105 (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 0.6.104 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 0.6.103 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 0.6.102 (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 0.6.101 (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 0.6.100 (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 0.6.99 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 0.6.98 (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 0.6.97 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 0.6.96 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 0.6.95 (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 0.6.94 (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 0.6.93 (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 0.6.92 (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 0.6.91 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 0.6.90 (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 0.6.89 (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 0.6.88 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 0.6.87 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 0.6.86 (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 0.6.85 (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 0.6.84 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 0.6.83 (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 0.6.82 (2026-07-26)


### Improvements

- Updated integration section title from "Build Your Own Exporter" to "Build Your Own Integration"


## 0.6.81 (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 0.6.80 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 0.6.79 (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 0.6.78 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 0.6.77 (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 0.6.76 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 0.6.75 (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 0.6.74 (2026-07-21)


### Improvements

- Upgraded integration dependencies (#1)


## 0.6.73 (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 0.6.72 (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


## 0.6.71 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.3


## 0.6.70 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.2


## 0.6.69 (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.1


## 0.6.68 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.45.0


## 0.6.67 (2026-07-15)


### Improvements

- Bumped ocean version to ^0.44.14


## 0.6.66 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.13


## 0.6.65 (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.12


## 0.6.64 (2026-07-13)


### Improvements

- Bumped ocean version to ^0.44.11


## 0.6.63 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.10


## 0.6.62 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.9


## 0.6.61 (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.8


## 0.6.60 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.7


## 0.6.59 (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.6


## 0.6.58 (2026-07-02)


### Improvements

- Bumped ocean version to ^0.44.5


## 0.6.57 (2026-06-30)


### Improvements

- Bumped ocean version to ^0.44.4


## 0.6.56 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.3


## 0.6.55 (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.2


## 0.6.54 (2026-06-25)


### Improvements

- Bumped ocean version to ^0.44.1


## 0.6.53 (2026-06-25)


### Improvements

- All Pydantic imports modified to v1 in order to allow for gradual migration to v2


## 0.6.52 (2026-06-22)


### Improvements

- Bumped ocean version to ^0.43.19


## 0.6.51 (2026-06-15)


### Improvements

- Bumped ocean version to ^0.43.18


## 0.6.50 (2026-06-11)


### Improvements

- Bumped ocean version to ^0.43.17


## 0.6.49 (2026-06-09)


### Improvements

- Bumped ocean version to ^0.43.16


## 0.6.48 (2026-06-07)


### Improvements

- Bumped ocean version to ^0.43.15


## 0.6.47 (2026-06-04)


### Improvements

- Add docs to custom SaaS installation types


## 0.6.46 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.14


## 0.6.45 (2026-06-03)


### Improvements

- Move custom ocean to Build Your Own Integration


## 0.6.44 (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.13


## 0.6.43 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.12


## 0.6.42 (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.11


## 0.6.41 (2026-06-01)


### Improvements

- Bumped ocean version to ^0.43.10


## 0.6.40 (2026-06-01)


### Improvements

- Added `lastPagePath` config for page pagination to support inverted stop signals (e.g. Spring `data.last`)


## 0.6.39 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.9


## 0.6.38 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.8


## 0.6.37 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.7


## 0.6.36 (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.6


## 0.6.35 (2026-05-29)


### Improvements

- Bumped ocean version to ^0.43.4


## 0.6.34 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.3


## 0.6.33 (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.2


## 0.6.32 (2026-05-26)


### Improvements

- Bumped ocean version to ^0.43.1


## 0.6.31 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.43.0


## 0.6.30 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.11


## 0.6.29 (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.10


## 0.6.28 (2026-05-24)


### Improvements

- Bumped ocean version to ^0.42.9


## 0.6.27 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.8


## 0.6.26 (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.7


## 0.6.25 (2026-05-20)


### Improvements

- Updated baseUrl format to url


## 0.6.24 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.6


## 0.6.23 (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.5


## 0.6.22 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.4


## 0.6.21 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.3


## 0.6.20 (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.2


## 0.6.19 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.1


## 0.6.18 (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.0


## 0.6.17 (2026-05-13)


### Improvements

- Bumped ocean version to ^0.41.9


## 0.6.16 (2026-05-12)


### Improvements

- Bumped ocean version to ^0.41.8


## 0.6.15 (2026-05-07)


### Improvements

- Bumped ocean version to ^0.41.7


## 0.6.14 (2026-04-30)


### Improvements

- Bumped ocean version to ^0.41.6


## 0.6.13 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.6.12 (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 0.6.11 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.4


## 0.6.10 (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.3


## 0.6.9 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.2


## 0.6.8 (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.1


## 0.6.7 (2026-04-20)


### Improvements

- Bumped ocean version to ^0.41.0


## 0.6.6 (2026-04-16)


### Improvements

- Bumped ocean version to ^0.40.7


## 0.6.5 (2026-04-15)


### Improvements

- Bumped ocean version to ^0.40.6


## 0.6.4 (2026-04-12)


### Improvements

- Bumped ocean version to ^0.40.5


## 0.6.3 (2026-04-09)


### Improvements

- Bumped ocean version to ^0.40.4


## 0.6.2 (2026-04-08)


### Improvements

- Bumped ocean version to ^0.40.3


## 0.6.1 (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.2


## 0.6.0 (2026-04-06)


### Improvements

- Removed beta tag for the custom integration


## 0.5.4-beta (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.1


## 0.5.3-beta (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.0


## 0.5.2-beta (2026-04-06)


### Improvements

- Bumped ocean version to ^0.39.1


## 0.5.1-beta (2026-04-05)


### Improvements

- Bumped ocean version to ^0.39.0


## 0.5.0-beta (2026-04-02)


### Features

- Added header_link pagination type for APIs using RFC 5988 Link header (GitHub, GitLab, Bitbucket)


## 0.4.30-beta (2026-03-30)


### Improvements

- Enabled formMappingEnabled flag


## 0.4.29-beta (2026-03-30)


### Improvements

- Bumped ocean version to ^0.38.27


## 0.4.28-beta (2026-03-25)


### Improvements

- Bumped ocean version to ^0.38.24


## 0.4.27-beta (2026-03-25)


### Bug Fixes

- Fixed NextLinkPagination bug where URL query parameters were stripped on subsequent requests


## 0.4.26-beta (2026-03-24)


### Improvements

- Bumped ocean version to ^0.38.23


## 0.4.25-beta (2026-03-22)


### Improvements

- Bumped ocean version to ^0.38.22


## 0.4.24-beta (2026-03-19)


### Improvements

- Bumped ocean version to ^0.38.21


## 0.4.23-beta (2026-03-18)


### Improvements

- Improved custom kind field description to better guide users on mapping API endpoints


## 0.4.22-beta (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.20


## 0.4.21-beta (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.19


## 0.4.20-beta (2026-03-17)


### Features

- Added NextLinkPagination handler for URL-based pagination


## 0.4.19-beta (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.18


## 0.4.18-beta (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.17


## 0.4.17-beta (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.16


## 0.4.16-beta (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.14


## 0.4.15-beta (2026-03-12)


### Improvements

- Bumped ocean version to ^0.38.12


## 0.4.14-beta (2026-03-11)


### Improvements

- Bumped ocean version to ^0.38.11


## 0.4.13-beta (2026-03-10)


### Improvements

- Bumped ocean version to ^0.38.10


## 0.4.12-beta (2026-03-09)


### Improvements

- Bumped ocean version to ^0.38.9


## 0.4.11-beta (2026-03-08)


### Improvements

- Bumped ocean version to ^0.38.7


## 0.4.10-beta (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.6


## 0.4.9-beta (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.5


## 0.4.8-beta (2026-03-02)


### Improvements

- Bumped ocean version to ^0.38.4


## 0.4.7-beta (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.3


## 0.4.6-beta (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.2


## 0.4.5-beta (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.1


## 0.4.4-beta (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.0


## 0.4.3-beta (2026-02-25)


### Improvements

- Bumped ocean version to ^0.37.3


## 0.4.2-beta (2026-02-24)


### Improvements

- Bumped ocean version to ^0.37.2


## 0.4.1-beta (2026-02-24)


### Improvements

- PortAppConfig model strict kinds enforcements


## 0.4.0-beta (2026-02-20)


### Improvements

- Added support for smart file based caching of API responses


## 0.3.13-beta (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.1


## 0.3.12-beta (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.0


## 0.3.11-beta (2026-02-17)


### Improvements

- Bumped ocean version to ^0.36.0


## 0.3.10-beta (2026-02-17)


### Improvements

- Bumped ocean version to ^0.35.8


## 0.3.9-beta (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.7


## 0.3.8-beta (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.6


## 0.3.7-beta (2026-02-12)


### Improvements

- Bumped ocean version to ^0.35.5


## 0.3.6-beta (2026-02-10)


### Improvements

- Updated requests to be made concurrently


## 0.3.5-beta (2026-02-05)


### Improvements

- Updated endpoint resolver to yield resolved endpoints and path parameters as they're discovered


## 0.3.4-beta (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.4


## 0.3.3-beta (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.3


## 0.3.2-beta (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.1


## 0.3.1-beta (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.0


## 0.3.0-beta (2026-01-29)


### Improvements

- Added custom authentication support to the custom integration


## 0.2.52-beta (2026-01-29)


### Improvements

- Bumped ocean version to ^0.34.0
- Updated endpoint resolver to yield resolved endpoints and path parameters as they're discovered


## 0.2.51-beta (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.1


## 0.2.50-beta (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.0


## 0.2.49-beta (2026-01-26)


### Improvements

- Bumped ocean version to ^0.32.17


## 0.2.48-beta (2026-01-22)


### Improvements

- Bumped ocean version to ^0.32.16


## 0.2.47-beta (2026-01-21)


### Improvements

- Bumped ocean version to ^0.32.15


## 0.2.46-beta (2026-01-20)


### Improvements

- Bumped ocean version to ^0.32.14


## 0.2.45-beta (2026-01-16)


### Improvements

- Bumped ocean version to ^0.32.13


## 0.2.44-beta (2026-01-15)


### Improvements

- Bumped ocean version to ^0.32.12


## 0.2.43-beta (2026-01-14)


### Improvements

- Bumped ocean version to ^0.32.11


## 0.2.42-beta (2026-01-11)


### Improvements

- Bumped ocean version to ^0.32.10


## 0.2.41-beta (2025-12-24)


### Improvements

- Enabled saas for the custom integration


## 0.2.40-beta (2025-12-24)


### Improvements

- Bumped ocean version to ^0.32.9


## 0.2.39-beta (2025-12-23)


### Improvements

- Convert custom integration to saas false


## 0.2.38-beta (2025-12-23)


### Improvements

- Added advanced configuration section to the custom integration


## 0.2.37-beta (2025-12-23)


### Improvements

- Bumped ocean version to ^0.32.8


## 0.2.36-beta (2025-12-22)


### Improvements

- Bumped ocean version to ^0.32.7


## 0.2.35-beta (2025-12-18)


### Improvements

- Bumped ocean version to ^0.32.5


## 0.2.34-beta (2025-12-16)


### Improvements

- Bumped ocean version to ^0.32.4


## 0.2.33-beta (2025-12-15)


### Improvements

- Bumped ocean version to ^0.32.3


## 0.2.32-beta (2025-12-14)


### Improvements

- Bumped ocean version to ^0.32.2


## 0.2.31-beta (2025-12-10)


### Improvements

- Bumped ocean version to ^0.32.1


## 0.2.30-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.32.0


## 0.2.29-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.7


## 0.2.28-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.6


## 0.2.27-beta (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.4


## 0.2.26-beta (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.3


## 0.2.25-beta (2025-12-07)


### Improvements

- Bumped ocean version to ^0.31.2


## 0.2.24-beta (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.1


## 0.2.23-beta (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.0


## 0.2.22-beta (2025-12-03)


### Improvements

- Bumped ocean version to ^0.30.7


## 0.2.21-beta (2025-12-01)


### Improvements

- Bumped ocean version to ^0.30.6


## 0.2.20-beta (2025-11-27)


### Improvements

- Bumped ocean version to ^0.30.5


## 0.2.19-beta (2025-11-26)


### Improvements

- Bumped ocean version to ^0.30.4


## 0.2.18-beta (2025-11-25)


### Improvements

- Bumped ocean version to ^0.30.3


## 0.2.17-beta (2025-11-24)


### Improvements

- Bumped ocean version to ^0.30.2


## 0.2.16-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.1


## 0.2.15-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.0


## 0.2.14-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.29.10


## 0.2.13-beta (2025-11-20)


### Improvements

- Bumped ocean version to ^0.29.9


## 0.2.12-beta (2025-11-19)


### Improvements

- Bumped ocean version to ^0.29.8


## 0.2.11-beta (2025-01-27)


### Bug Fixes

- Fixed timeout configuration to use Ocean's core `client_timeout` capability directly - removed duplicate timeout parameter to fully leverage Ocean's core functionality
- Fixed SSL verification (`verify_ssl`) configuration not being properly applied to HTTP requests
- Fixed data path auto-detection logic to correctly handle explicit `data_path` configurations vs auto-detection scenarios


## 0.2.2 (2025-04-11)


### Improvements

Fixed docs shown in generic http integration


## 0.2.1 (2025-03-11)


### Improvements

Added docs to other installation methods in custom integration other than helm


## 0.1.0 (2024-01-01)


### Features

- Initial release of HTTP Server integration
- Support for multiple authentication methods (Bearer token, Basic auth, API key, none)
- Support for multiple pagination patterns (offset/limit, page/size, cursor-based, none)
- Configurable HTTP client with timeout and SSL verification settings
- Standard Ocean resource mapping with JQ transformations
- Automatic data extraction from common response formats
- Comprehensive error handling and logging
- Complete documentation and examples
