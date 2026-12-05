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

def check_external_token(company_id, user_id, external_api_token):
    # check if the combination of company id, user id and external API token is correct. If not then return a forbidden
    # the external API key is in the PluginData field
    with ITSRestAPIDB.session_scope(company_id) as session:
        external_manager = session.query(ITSRestAPIORMExtensions.SecurityUser).filter(
            ITSRestAPIORMExtensions.SecurityUser.CompanyID == company_id).filter(
            ITSRestAPIORMExtensions.SecurityUser.ID == user_id).first()

        external_api_token_from_user = ""
        try:
            if external_manager is not None and external_manager.IsOfficeUser:
                external_api_token_from_user = ITSEncrypt.decrypt_string(external_manager.APIKey)
        except:
            pass

        if external_api_token_from_user == external_api_token and external_api_token_from_user != "" and external_api_token_from_user != "undefined":
             # the call is valid
            return True
        else:
            return False