# Copyright (C) 2018-2026 Quopt IT Services B.V.
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Quopt-Commercial
#
# This file is part of ITR (ITR-Public-API). It is dual licensed. You may use it
# under the terms of:
#   - the GNU Affero General Public License, version 3, as published by the
#     Free Software Foundation (see the LICENSE file), or
#   - a commercial licence agreement with Quopt IT Services B.V. (see LICENSING.md).
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU Affero General Public License for details.

import json

import ITSRestAPIORMExtensions
import ITSRestAPIORM
import ITSRestAPIDB
import ITSEncrypt
import ITSRestAPILogin
import hmac, uuid
from ITSLogging import app_log

def check_external_client(company_id, client_id, client_secret):
    """CHG-001 (decision 55): checks the CompanyID, ClientID and ClientSecret headers.

    Returns (api_user, status). api_user is a dict with ID, UserName and CompanyID when the client is
    valid, otherwise None. status is 200, 401 (unknown company, unknown client, wrong secret: always the
    same answer) or 403 (valid secret, but the organisation or the API user may not use the API now).
    The organisation is checked in the master database first and the customer database is opened
    without creating it, so a request can never make the server create a database."""
    from sqlalchemy import func as sql_func
    try:
        company_id = str(uuid.UUID(str(company_id)))
        client_id = str(uuid.UUID(str(client_id)))
    except Exception:
        app_log.info('External API: invalid company or client id')
        return None, 401
    if client_secret is None or str(client_secret).strip() == "":
        return None, 401

    # 1. the organisation must exist in the master database
    with ITSRestAPIDB.session_scope("") as mastersession:
        company = mastersession.query(ITSRestAPIORMExtensions.SecurityCompany).filter(
            ITSRestAPIORMExtensions.SecurityCompany.ID == company_id).first()
        if company is None:
            app_log.info('External API: unknown company %s', company_id)
            return None, 401
        company_may_use_api = mastersession.query(ITSRestAPIORMExtensions.SecurityCompany).filter(
            ITSRestAPIORMExtensions.SecurityCompany.ID == company_id).filter(
            ITSRestAPIORMExtensions.SecurityCompany.Active == True).filter(
            ITSRestAPIORMExtensions.SecurityCompany.AllowExternalAPI == True).filter(
            ITSRestAPIORMExtensions.SecurityCompany.LicenseEndDate > sql_func.now()).count() > 0

    # 2. the API user in the customer database, opened without creating it
    try:
        engine = ITSRestAPIDB.get_db_engine_connection_client(company_id, False)
        with engine.connect() as conn:
            row = conn.exec_driver_sql(
                'select "ID", "UserName", "ApiSecretHash", "Active", ("EndDateLicense" > now()), "ApiSecretHash2" from "SecurityUsers" '
                'where "ID" = %(client_id)s and "UserType" = 2',
                dict(client_id=client_id)).first()
    except Exception as e:
        app_log.info('External API: customer database not available for company %s', company_id)
        return None, 401
    # an API user has two secrets (slot 1 and 2, owner 2026-12-13); either one is accepted, an empty slot never
    stored_hashes = [] if row is None else [h for h in (row[2], row[5]) if h not in (None, "")]
    if row is None or len(stored_hashes) == 0 or not row[4]:
        app_log.info('External API: unknown client %s for company %s', client_id, company_id)
        return None, 401
    given_hash = ITSRestAPILogin.hash_api_secret(str(client_secret), client_id)
    matches = [hmac.compare_digest(given_hash, h) for h in stored_hashes]  # compare with both, always
    if not any(matches):
        app_log.info('External API: wrong secret for client %s of company %s', client_id, company_id)
        return None, 401

    # 3. valid secret: now the organisation and the user may be told why they are refused
    if not company_may_use_api or not row[3]:
        app_log.info('External API: client %s of company %s may not use the API (organisation or user)', client_id, company_id)
        return None, 403
    app_log.info('External API: client %s of company %s accepted', client_id, company_id)
    return {"ID": client_id, "UserName": row[1], "CompanyID": company_id}, 200
