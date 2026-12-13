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

import os
import subprocess

os.chdir(os.path.dirname(os.path.realpath(__file__)))
#subprocess.run(['pip', 'install', '--upgrade','pip'])
#subprocess.run(['pip', 'install', '-r', 'requirements.txt'])

from flask import Flask, jsonify, request, url_for, render_template
import datetime
import json
import time
import hashlib, uuid
import types
import traceback
import shutil
from flask_cors import CORS
from flask_compress import Compress
from datetime import datetime, timezone, timedelta
from waitress import serve
import sys
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_limiter.wrappers import Limit, LimitGroup
import threading
import traceback
import platform

# Change this line for a non standard REST API installation path
sys.path.insert(0, '.')
sys.path.insert(0, '../ITS rest api/')
sys.path.insert(0, '../API/')

app = Flask(__name__, instance_relative_config=True)
app.config.from_pyfile('application.cfg')
try:
    if app.config['APIFOLDER'] != "":
        sys.path.insert(0, app.config['APIFOLDER'])
        print('Extra insert : ', app.config['APIFOLDER'])
except:
    pass

import ITSRestAPILogin
import ITSMailer
import ITSRestAPIORMExtensions
import ITSRestAPIORM
import ITSRestAPIDB
import ITSRestAPISettings
import ITSJsonify
from ITSRestAPIORMExtendedFunctions import *
from ITSLogging import *
from ITSPrefixMiddleware import *
import ITSTranslate
import ITSHelpers
import ITSExternalToken
import ITSEncrypt
import urllib.parse
import secrets, string
from ITSSessionTriggers import sessionTestPostTrigger
from ITSHelpers import getIP, getWWW, getWWWForToken

def get_browser_id():
    try:
        try:
            token = request.headers['SessionID']
            company_id, user_id, token_validated, token_session_id = ITSRestAPILogin.get_info_with_session_token(token)
            return token_session_id
        except:
            pass

        remhost = "x"
        try:
            remhost = request.environ['REMOTE_HOST']
        except:
            pass

        return getIP(request) + ":" + request.environ['REMOTE_PORT'] + "-" + remhost
    except:
        #app_log.error("Unknown browser ID found, %s returned", get_remote_address())
        return get_remote_address()

app = Flask(__name__, instance_relative_config=True)
app.wsgi_app = PrefixMiddleware(app.wsgi_app, prefix='/externalapi')
app.json_encoder = ITSJsonify.CustomJSONEncoder
# Compression of API responses in Python only when COMPRESS_API_RESPONSES = 'Y' (environment or application.cfg).
# Normally the web server in front compresses (Docker: nginx). Set it to Y where it does not, for example IIS
# without dynamic compression.
def api_compression_enabled():
    value = os.environ.get('COMPRESS_API_RESPONSES') or app.config.get('COMPRESS_API_RESPONSES', '')
    return str(value).strip().upper() == 'Y'
if api_compression_enabled():
    Compress(app)
CORS(app)
limiter = Limiter(get_browser_id, app=app, storage_uri="memory://")
compress = Compress()

LastAPIRefresh = ""
waitress_thread = ""

startRequestTimer = {}

@app.before_request
def before_request_callback():
    global startRequestTimer
    startRequestTimer[request.path] = time.time()

@app.teardown_request
def teardown_request(exception=None):
    global startRequestTimer

    endRequestTimer = time.time()
    company_id = "x"
    user_id = "x"
    browser_id = "x"
    ip_address = "x.x.x.x"
    try:
        ip_address = getIP(request)
    except:
        pass

    try:
        company_id = request.headers['CompanyID']
    except:
        pass

    try:
        user_id = request.headers['SessionID']
    except:
        pass

    try:
        browser_id = request.headers['BrowserID']
    except:
        pass

    try:
        app_log.info('Method called %s, %s, %s, %s, %s, %s, Timing %s', request.path, request.method, company_id, user_id,
                     ip_address, browser_id, str(endRequestTimer - startRequestTimer[request.path]))
        del startRequestTimer[request.path]
    except:
        app_log.info('Method called %s, %s, %s, %s, %s, x, Timing x', request.path, request.method, company_id, user_id, ip_address)


@app.errorhandler(500)
def internal_error(error):
    app_log.error("Internal server error 500 : %s", error)
    return "500 error"

@app.route('/test401')
def route_test401():
    return 'Not authorised', 401

# process the API request

@app.route('/')
def hello_world():
    return "A friendly greeting from the external ITR Rest API!", 200

# CHG-001 (decision 55): every call is authenticated with the headers CompanyID, ClientID and ClientSecret
# of an API user (type 2). GetURLForPublicTest and GetURLForViewingResults no longer exist (decisions 29, D1).
OLD_AUTHENTICATION_MESSAGE = "This authentication method is no longer supported. Use CompanyID, ClientID and ClientSecret."

def authenticate_external_client():
    """Returns (api_user, None) for a valid client, or (None, (body, status)) to return to the caller."""
    if 'ClientID' not in request.headers and ('UserID' in request.headers or 'ExternalAPIToken' in request.headers):
        return None, (OLD_AUTHENTICATION_MESSAGE, 401)
    api_user, status = ITSExternalToken.check_external_client(request.headers.get('CompanyID', ''),
                                                             request.headers.get('ClientID', ''),
                                                             request.headers.get('ClientSecret', ''))
    if status == 200:
        return api_user, None
    if status == 403:
        return None, ("This organisation or API user may not use the external API", 403)
    return None, ("Unknown client or wrong secret", 401)

EMPTY_GUID = '00000000-0000-0000-0000-000000000000'

def bad_request(error, errors):
    return app.response_class(response=json.dumps({"Error": error, "Errors": errors}), status=400,
                              mimetype='application/json')

def norm_or_empty(value):
    value = "" if value is None else str(value).strip()
    return EMPTY_GUID if value == "" else str(uuid.UUID(value))

def find_test_for_company(company_id, test_id):
    """Looks a test up as ScoreTest does: the customer database first, then the master database.
    Returns (test, from_master) or (None, False)."""
    with ITSRestAPIDB.session_scope(company_id) as qry_session:
        test = qry_session.query(ITSRestAPIORMExtensions.Test).filter(ITSRestAPIORMExtensions.Test.ID == test_id).first()
        if test is not None:
            qry_session.expunge(test)
            return test, False
    with ITSRestAPIDB.session_scope("") as qry_session:
        test = qry_session.query(ITSRestAPIORMExtensions.Test).filter(ITSRestAPIORMExtensions.Test.ID == test_id).first()
        if test is not None:
            qry_session.expunge(test)
            return test, True
    return None, False

def norm_ids_of_test(test):
    try:
        return [str(norm.get('id', '')).lower() for norm in json.loads(test.norms)]
    except Exception:
        return []

def login_base_url():
    # the web client is served from the root of the same server as /externalapi
    scheme = request.headers.get('X-Forwarded-Proto', request.scheme)
    host = request.headers.get('X-Forwarded-Host', request.host)
    return scheme + "://" + host + "/"

# CHG-001 (§4.4b, decisions 29-37): create a candidate with its own login and a session with tests and norms
@app.route('/CreateSession', methods=['POST'])
def create_session():
    api_user, refusal = authenticate_external_client()
    if refusal is not None:
        return refusal
    company_id = api_user['CompanyID']

    try:
        body = json.loads(request.get_data(as_text=True))
        if not isinstance(body, dict):
            raise ValueError()
    except Exception:
        return bad_request("The session was not created. The body is not valid JSON.", [{"Field": "Body", "Error": "Not valid JSON"}])

    candidate_name = str(body.get('Candidate', '') or '').strip()[:200]
    language = str(body.get('Language', '') or '').strip() or 'en'
    tests = body.get('Tests', [])
    if candidate_name == "":
        return bad_request("The session was not created. Candidate is required.", [{"Field": "Candidate", "Error": "Candidate is required"}])
    if not isinstance(tests, list) or len(tests) == 0:
        return bad_request("The session was not created. Add at least one test.", [{"Field": "Tests", "Error": "At least one test is required"}])

    with ITSRestAPIDB.session_scope("") as mastersession:
        company = mastersession.query(ITSRestAPIORMExtensions.SecurityCompany).filter(
            ITSRestAPIORMExtensions.SecurityCompany.ID == company_id).first()
        no_public_tests = bool(company.NoPublicTests)
        has_credit = company.CurrentCreditLevel > 0 or bool(company.AllowNegativeCredits)

    # check every test and norm first; nothing is created when one is wrong (decisions 33 and 45)
    errors = []
    checked_tests = []
    for position, entry in enumerate(tests, start=1):
        entry = entry if isinstance(entry, dict) else {}
        test_id_text = str(entry.get('TestID', '') or '')
        try:
            test_id = str(uuid.UUID(test_id_text))
        except Exception:
            errors.append({"Test": position, "TestID": test_id_text, "Error": "Not a valid id"})
            continue
        test, from_master = find_test_for_company(company_id, test_id)
        if test is None:
            errors.append({"Test": position, "TestID": test_id, "Error": "Test not found"})
            continue
        if from_master and no_public_tests:
            errors.append({"Test": position, "TestID": test_id, "Error": "Public tests may not be used by this organisation"})
        if not test.Active:
            errors.append({"Test": position, "TestID": test_id, "Error": "Test is archived"})
        if not test.SupportsTestTaking:
            errors.append({"Test": position, "TestID": test_id, "Error": "Test does not support test taking"})
        if test.TestType != 0:
            errors.append({"Test": position, "TestID": test_id, "Error": "Test is not a person test"})
        known_norms = norm_ids_of_test(test)
        norms = []
        for norm_key in ['Norm1', 'Norm2', 'Norm3']:
            norm_text = str(entry.get(norm_key, '') or '').strip()
            try:
                norm_id = norm_or_empty(norm_text)
            except Exception:
                errors.append({"Test": position, "TestID": test_id, "NormID": norm_text, "Error": "Not a valid id"})
                norms.append(EMPTY_GUID)
                continue
            if norm_id != EMPTY_GUID and norm_id.lower() not in known_norms:
                errors.append({"Test": position, "TestID": test_id, "NormID": norm_id, "Error": "Norm not found in this test"})
            norms.append(norm_id)
        checked_tests.append({"TestID": test_id, "TestName": test.Description if test.Description != "" else test.TestName, "Norms": norms})
    if len(errors) > 0:
        return bad_request("The session was not created. Check the test ids and norm ids below.", errors)

    if not has_credit:
        return "Out of credits. A session can only be created while there is credit left.", 403

    limit_reached, max_open = ORMExtendedFunctions.open_sessions_limit_reached(company_id)
    if limit_reached:
        return "Maximum number of open sessions reached (" + str(max_open) + "). Finish or archive sessions first.", 429

    # create the candidate, its login, the session and its tests
    person_id = str(uuid.uuid4())
    session_id = str(uuid.uuid4())
    login_name = "APIsession" + str(uuid.uuid4())
    # same password form as create_or_update_testrun_user makes for a candidate without a password
    password = ''.join(secrets.choice(string.ascii_letters + string.digits) for i in range(8))
    description = ("API session created by " + str(api_user['UserName']) + " for " + candidate_name)[:200]
    session_tests = []
    with ITSRestAPIDB.session_scope(company_id) as qry_session:
        person = ITSRestAPIORMExtensions.ClientPerson()
        person.ID = uuid.UUID(person_id)
        person.CompanyID = company_id
        person.EMail = login_name
        person.LastName = candidate_name
        person.Password = ITSEncrypt.encrypt_string(password)
        person.Active = True
        person.ManagedByUserID = api_user['ID']
        qry_session.add(person)

        new_session = ITSRestAPIORMExtensions.ClientSession()
        new_session.ID = uuid.UUID(session_id)
        new_session.Active = True
        new_session.SessionType = 0
        new_session.Status = 10
        new_session.SessionState = "Ready"
        new_session.Description = description
        new_session.AllowedStartDateTime = datetime.now()
        new_session.AllowedEndDateTime = datetime(2100, 1, 1)
        new_session.PersonID = person_id
        new_session.GroupID = EMPTY_GUID
        new_session.GroupSessionID = EMPTY_GUID
        new_session.ManagedByUserID = api_user['ID']
        qry_session.add(new_session)
        qry_session.flush()

        for sequence, checked in enumerate(checked_tests):
            session_test = ITSRestAPIORMExtensions.ClientSessionTest()
            session_test.ID = uuid.uuid4()
            session_test.SessionID = uuid.UUID(session_id)
            session_test.PersID = uuid.UUID(person_id)
            session_test.TestID = uuid.UUID(checked["TestID"])
            session_test.Sequence = sequence
            session_test.Status = 10
            session_test.HowTheTestIsTaken = 10
            session_test.NormID1 = checked["Norms"][0]
            session_test.NormID2 = checked["Norms"][1]
            session_test.NormID3 = checked["Norms"][2]
            session_test.Scores = "{}"
            session_test.Results = "{}"
            session_test.TestLanguage = ""
            qry_session.add(session_test)
            session_tests.append({"ID": str(session_test.ID), "TestID": checked["TestID"], "TestName": checked["TestName"],
                                  "Status": 10, "NormID1": checked["Norms"][0], "NormID2": checked["Norms"][1],
                                  "NormID3": checked["Norms"][2]})

    # the login in the master database only after the customer database is saved, so a failure leaves no login behind
    ITSRestAPILogin.create_or_update_testrun_user(uuid.UUID(person_id), company_id, login_name, password, True, False)
    app_log.info('CreateSession: session %s created by client %s of company %s', session_id, api_user['ID'], company_id)
    login_url = login_base_url() + "?AutoLogin&UserID=" + login_name + "&Password=" + password + \
                "&SessionID=" + session_id + "&Lang=" + urllib.parse.quote(language)
    answer = {"ID": session_id, "Description": description, "Status": 10,
              "Candidate": {"ID": person_id, "Name": candidate_name},
              "Login": {"URL": login_url, "UserName": login_name, "Password": password},
              "SessionTests": session_tests}
    return app.response_class(response=json.dumps(answer), status=200, mimetype='application/json')

# CHG-001 (§4.4b, decisions 24-35, 49, 60, 65, 66): return a session of the organisation with the answers and scores
# of every finished test. Every finished test is billed first (as in the office), then scored and normed on the
# server with score_test.js and the scores are saved, as the office does when a consultant opens the session.
RETRIEVE_INTERVAL_SECONDS = 300
CONTAINER_SESSION_TYPES = [100, 1000, 200, 1200]

def strip_internal_keys(value):
    # the stored answers and scores hold every screen, component and scale twice: by name and as "__<id>"
    if isinstance(value, dict):
        return {k: strip_internal_keys(v) for k, v in value.items()
                if not str(k).startswith("__") and k != "persistentProperties"}
    if isinstance(value, list):
        return [strip_internal_keys(v) for v in value]
    return value

def json_or_empty(text):
    try:
        value = json.loads(text) if text not in (None, "") else {}
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}

def test_definition_json(test_id):
    """The test definition as ScoreTest reads it: the customer database first, then the master database.
    Returns the JSON text or None when the test no longer exists."""
    test_as_json = ITSRestAPIORMExtensions.Test().return_single_object(request, ITR_minimum_access_levels.for_all, test_id)
    if isinstance(test_as_json, tuple) and test_as_json[1] != 200:
        test_as_json = ITSRestAPIORMExtensions.Test().return_single_object(request, ITR_minimum_access_levels.for_all,
                                                                          test_id, master_database_query=True)
    if isinstance(test_as_json, tuple):
        return None
    return test_as_json.data.decode()

def score_stored_session_test(session_test, test_json_text):
    """Scores and norms a stored session test with score_test.js. The temporary files are named after the
    session test, so two calls at the same time cannot overwrite each other's files.
    Returns (scores_text, warnings); raises an exception on a scoring error."""
    basedir = os.path.join(os.sep, app.root_path, 'instance', 'NodeJS')
    if not os.path.exists(basedir):
        os.makedirs(basedir)
    base_name = str(session_test["ID"])
    try:
        with open(os.path.join(basedir, base_name + '.test'), 'w') as f:
            f.write(test_json_text)
        with open(os.path.join(basedir, base_name + '.in'), 'w') as f:
            f.write(session_test["Results"] if session_test["Results"] not in (None, "") else "{}")
        with open(os.path.join(basedir, base_name + '.sessiontest'), 'w') as f:
            f.write(json.dumps({"PluginData": json_or_empty(session_test["PluginData"]),
                                "Scores": json_or_empty(session_test["Scores"])}))
        webfoldername = ITSRestAPISettings.get_setting('WEBFOLDER')
        par_array = ['node', 'score_test.js', 'norm1=' + str(session_test["NormID1"] or ""),
                     'norm2=' + str(session_test["NormID2"] or ""), 'norm3=' + str(session_test["NormID3"] or ""),
                     'candidate=' + base_name, 'basedir=' + webfoldername, 'datadir=' + basedir]
        proc = subprocess.run(par_array, cwd=os.path.join(os.sep, app.root_path, 'NodeJS'), stderr=subprocess.STDOUT,
                              stdout=subprocess.PIPE, encoding='utf-8', timeout=60)
        output = proc.stdout or ""
        out_file = os.path.join(basedir, base_name + '.out')
        if not os.path.exists(out_file):
            app_log.error('RetrieveSession: scoring of session test %s failed: %s', base_name, output[-2000:])
            raise Exception("Scoring failed")
        with open(out_file, 'r') as f:
            scores_text = f.read()
        warnings = [line.strip()[len('WARNING: '):] for line in output.splitlines() if line.strip().startswith('WARNING: ')]
        return scores_text, warnings
    finally:
        remove_temp_files(base_name, basedir)
        if os.path.exists(os.path.join(basedir, base_name + '.sessiontest')):
            os.remove(os.path.join(basedir, base_name + '.sessiontest'))

def html_for_session(session_tests_out):
    # decision 49: plain tables with only names from the test definitions and the values, escaped.
    # Layout (owner 2026-12-13): one table per finished test. Header: the test name, then a row with empty cells
    # above the scale names and the raw scores and the name of each applied norm. Then per scale: scale name,
    # raw score, norm score 1, 2, 3. No fixed texts, so the raw score column has an empty header.
    import html as html_lib
    esc = lambda value: html_lib.escape(str(value))
    tables = []
    for st in session_tests_out:
        if "Scores" not in st:
            continue
        definition = st.pop("_definition", None) or {}
        norms_by_id = {str(n.get("id", "")).lower(): n for n in definition.get("norms", [])}
        applied = []
        for postfix, key in [("", "NormID1"), ("2", "NormID2"), ("3", "NormID3")]:
            norm = norms_by_id.get(str(st.get(key, "")).lower())
            if norm is not None:
                applied.append((postfix, norm))
        rows = ["<thead><tr><th colspan=\"" + str(2 + len(applied)) + "\">" + esc(st.get("TestName", "")) + "</th></tr>",
                "<tr><th></th><th></th>" + "".join("<th>" + esc(norm.get("normDescription", "")) + "</th>" for postfix, norm in applied) + "</tr></thead><tbody>"]
        for scale in definition.get("scales", []):
            if not scale.get("showScale", True):
                continue
            score = st["Scores"].get(scale.get("scaleVarName", ""), {})
            if not isinstance(score, dict):
                continue
            cells = [scale.get("scaleDescription", ""), score.get("Score", "")] + [score.get("NormScore" + postfix, "") for postfix, norm in applied]
            rows.append("<tr>" + "".join("<td>" + esc(c) + "</td>" for c in cells) + "</tr>")
        tables.append("<table>" + "".join(rows) + "</tbody></table>")
    return "".join(tables)

@app.route('/RetrieveSession/<session_id>', methods=['GET'])
def retrieve_session(session_id):
    api_user, refusal = authenticate_external_client()
    if refusal is not None:
        return refusal
    company_id = api_user['CompanyID']
    not_found = ("Session not found", 404)
    try:
        session_id = str(uuid.UUID(session_id))
    except Exception:
        return not_found
    as_html = request.headers.get('Format', 'json').strip().lower() == 'html'

    # the session must exist in this organisation and not be a container (group record or public template);
    # then the rate limit, per format: JSON and HTML may each be retrieved once every 5 minutes (RetrievedAt and
    # RetrievedHtmlAt). The column is set in the same statement, so two calls at once cannot both pass
    engine = ITSRestAPIDB.get_db_engine_connection_client(company_id, False)
    with engine.begin() as conn:
        found = conn.exec_driver_sql('select "SessionType" from "ClientSessions" where "ID" = %(id)s',
                                     dict(id=session_id)).first()
        if found is None or found[0] in CONTAINER_SESSION_TYPES:
            return not_found
        column = '"RetrievedHtmlAt"' if as_html else '"RetrievedAt"'
        claimed = conn.exec_driver_sql(
            'update "ClientSessions" set ' + column + ' = now() where "ID" = %(id)s and (' + column + ' is null or ' +
            column + ' <= now() - interval \'' + str(RETRIEVE_INTERVAL_SECONDS) + ' seconds\') returning "ID"',
            dict(id=session_id)).first()
        if claimed is None:
            seconds_left = conn.exec_driver_sql(
                'select greatest(1, ceil(extract(epoch from (' + column + ' + interval \'' + str(RETRIEVE_INTERVAL_SECONDS) +
                ' seconds\' - now())))) from "ClientSessions" where "ID" = %(id)s', dict(id=session_id)).first()[0]
            seconds_left = int(seconds_left)
            response = app.response_class(response=json.dumps(
                {"Error": "This session can be retrieved once every 5 minutes as " + ("HTML" if as_html else "JSON") +
                          ". Try again in " + str(seconds_left) + " seconds."}),
                status=429, mimetype='application/json')
            response.headers['Retry-After'] = str(seconds_left)
            return response

    try:
        with ITSRestAPIDB.session_scope(company_id) as qry_session:
            session = qry_session.query(ITSRestAPIORMExtensions.ClientSession).filter(
                ITSRestAPIORMExtensions.ClientSession.ID == session_id).first()
            session_info = {"ID": session_id, "Description": session.Description, "Status": session.Status,
                            "CallbackResult": session.CallbackResult, "PersonID": str(session.PersonID)}
            person = qry_session.query(ITSRestAPIORMExtensions.ClientPerson).filter(
                ITSRestAPIORMExtensions.ClientPerson.ID == session.PersonID).first()
            person_info = None if person is None else {"ID": str(person.ID), "EMail": person.EMail,
                                                       "LastName": person.LastName, "Password": person.Password}
            session_test_rows = qry_session.query(ITSRestAPIORMExtensions.ClientSessionTest).filter(
                ITSRestAPIORMExtensions.ClientSessionTest.SessionID == session_id).order_by(
                ITSRestAPIORMExtensions.ClientSessionTest.Sequence).all()
            session_tests = [{"ID": str(st.ID), "TestID": str(st.TestID), "Status": st.Status, "Billed": st.Billed,
                              "NormID1": str(st.NormID1), "NormID2": str(st.NormID2), "NormID3": str(st.NormID3),
                              "TestStart": st.TestStart, "TestEnd": st.TestEnd, "Results": st.Results,
                              "Scores": st.Scores, "PluginData": st.PluginData} for st in session_test_rows]

        session_tests_out = []
        for st in session_tests:
            out = {"ID": st["ID"], "TestID": st["TestID"], "Status": st["Status"], "NormID1": st["NormID1"],
                   "NormID2": st["NormID2"], "NormID3": st["NormID3"]}
            session_tests_out.append(out)
            test_json_text = test_definition_json(st["TestID"])
            definition = json_or_empty(test_json_text) if test_json_text is not None else {}
            for list_field in ["scales", "norms"]:
                if isinstance(definition.get(list_field), str):
                    try:
                        definition[list_field] = json.loads(definition[list_field])
                    except Exception:
                        definition[list_field] = []
            out["TestName"] = definition.get("Description", "") or definition.get("TestName", "")
            if test_json_text is None:
                out["Error"] = "The test no longer exists"
                continue
            if st["Status"] < 30:
                continue
            # billing first, as in the office (decision 28)
            if not st["Billed"]:
                sessionTestPostTrigger(company_id, api_user['ID'], st["ID"], "en",
                                       os.path.join(os.sep, app.root_path, 'instance', 'translations'),
                                       credit_usage_source="External API RetrieveSession")
                with ITSRestAPIDB.session_scope(company_id) as qry_session:
                    billed = qry_session.query(ITSRestAPIORMExtensions.ClientSessionTest.Billed).filter(
                        ITSRestAPIORMExtensions.ClientSessionTest.ID == st["ID"]).first()[0]
                if not billed:
                    out["Error"] = "The session test is not invoiced yet. You are out of credits."
                    continue
            try:
                scores_text, warnings = score_stored_session_test(st, test_json_text)
            except Exception:
                app_log.error('RetrieveSession: scoring error in session test %s: %s', st["ID"], traceback.format_exc())
                out["Error"] = "The test could not be scored"
                continue
            with ITSRestAPIDB.session_scope(company_id) as qry_session:
                qry_session.query(ITSRestAPIORMExtensions.ClientSessionTest).filter(
                    ITSRestAPIORMExtensions.ClientSessionTest.ID == st["ID"]).update(
                    {ITSRestAPIORMExtensions.ClientSessionTest.Scores: scores_text}, synchronize_session=False)
            out["TestStart"] = st["TestStart"]
            out["TestEnd"] = st["TestEnd"]
            out["Results"] = strip_internal_keys(json_or_empty(st["Results"]))
            out["Scores"] = strip_internal_keys(json_or_empty(scores_text))
            if len(warnings) > 0:
                out["Warnings"] = warnings
            out["_definition"] = definition

        if as_html:
            return app.response_class(response=html_for_session(session_tests_out), status=200, mimetype='text/html')

        for out in session_tests_out:
            out.pop("_definition", None)
        answer = {"ID": session_info["ID"], "Description": session_info["Description"], "Status": session_info["Status"],
                  "CallbackResult": session_info["CallbackResult"]}
        if person_info is not None and person_info["EMail"].startswith("APIsession"):
            # a session of CreateSession: the external system made this candidate and login itself (decision 66)
            password = ITSEncrypt.decrypt_string(person_info["Password"])
            answer["Candidate"] = {"ID": person_info["ID"], "Name": person_info["LastName"]}
            answer["Login"] = {"URL": login_base_url() + "?AutoLogin&UserID=" + person_info["EMail"] + "&Password=" +
                                      password + "&SessionID=" + session_id,
                               "UserName": person_info["EMail"], "Password": password}
        else:
            # an office session: only the ID and the login code of the person, no name or password (decision 66)
            answer["Candidate"] = {"ID": session_info["PersonID"],
                                   "LoginCode": person_info["EMail"] if person_info is not None else ""}
        answer["SessionTests"] = session_tests_out
        app_log.info('RetrieveSession: session %s retrieved by client %s of company %s', session_id, api_user['ID'], company_id)
        return app.response_class(response=json.dumps(answer, default=str), status=200, mimetype='application/json')
    except Exception:
        app_log.error('RetrieveSession: error for session %s: %s', session_id, traceback.format_exc())
        return "An error occurred while processing your request", 500

@app.route('/ScoreTest/<identity>')
def score_test(identity):
    api_user, refusal = authenticate_external_client()
    if refusal is not None:
        return refusal
    company_id = uuid.UUID(api_user['CompanyID'])
    user_id = uuid.UUID(api_user['ID'])
    identity = uuid.UUID(identity)

    basedir = os.path.join(os.sep, app.root_path, 'instance', 'NodeJS')
    # ensure basedir exists
    if not os.path.exists(basedir):
        os.makedirs(basedir)

    langdir = os.path.join(os.sep, app.root_path, 'instance', 'translations')
    if not os.path.exists(langdir):
        os.makedirs(langdir)

    webfoldername = ITSRestAPISettings.get_setting('WEBFOLDER')

    nodepath = ITSRestAPISettings.get_setting('NODEPATH')

    if True:  # authenticated above (CHG-001); the block is kept so the scoring code itself is unchanged
        try:
            reference_id = str(uuid.UUID(request.headers['ReferenceID']))
            norm1 = request.headers.get('Norm1', "")
            norm2 = request.headers.get('Norm2', "")
            norm3 = request.headers.get('Norm3', "")
            langcode = "en"
            try:
                langcode = request.headers['Language']
            except:
                pass

            test_as_json = ""
            test_as_json = ITSRestAPIORMExtensions.Test().return_single_object(request,
                                                                                ITR_minimum_access_levels.for_all,
                                                                                identity)
            try:
                if test_as_json[1] != 200:
                    test_as_json = ITSRestAPIORMExtensions.Test().return_single_object(request,
                                                                                   ITR_minimum_access_levels.for_all,
                                                                                   identity, master_database_query=True)

                if test_as_json[1] != 200:
                    return test_as_json
            except:
                pass

            temp_test = test_as_json.data.decode()
            testfile = open(os.path.join(os.sep, basedir, str(reference_id)+'.test'), 'w')
            testfile.write(temp_test)
            testfile.close()

            data = request.data.decode()
            infile = open(os.path.join(os.sep, basedir, str(reference_id)+'.in'), 'w')
            infile.write(data)
            infile.close()

            # now start node and process the files
            # node score_test.js norm1= norm2= norm3= candidate basedir=C:\Users\bgars\WebstormProjects\ITS2 "datadir=C:\Users\bgars\PycharmProjects\ITS public rest api\instance\NodeJS"
            working_dir=os.path.join(os.sep, app.root_path, 'NodeJS')
            use_popen = False
            if os.name == 'nt':
                if platform.release() == '10' or platform.release() == '11':
                    par_array= [ 'node', 'score_test.js', 'norm1=' + norm1 ,'norm2=' + norm2,'norm3=' + norm3, 'candidate=' + reference_id, 'basedir='+ webfoldername, 'datadir=' + basedir ]
                else:
                    use_popen = True
                    node_program = os.path.join(os.sep, nodepath, "node.exe")
                    par_array = ['cmd', '/C', node_program, 'score_test.js', 'norm1=' + norm1, 'norm2=' + norm2,
                                 'norm3=' + norm3, 'candidate=' + reference_id, 'basedir=' + webfoldername ,
                                 'datadir=' + basedir ]
            else:
                par_array= [ 'node', 'score_test.js', 'norm1=' + norm1 ,'norm2=' + norm2,'norm3=' + norm3, 'candidate=' + reference_id, 'basedir='+ webfoldername, 'datadir=' + basedir ]
            test_bat = ' '.join(par_array)
            test_bat_file = open(os.path.join(os.sep, basedir, str(reference_id)+'.bat'), 'w')
            test_bat_file.writelines(test_bat)
            test_bat_file.close()
            if use_popen:
                proc = subprocess.Popen(par_array, cwd=working_dir, stderr=subprocess.STDOUT, stdout=subprocess.PIPE, encoding='utf-8')
                output, stderr = proc.communicate()
            else:
                proc = subprocess.run(par_array, cwd=working_dir, stderr=subprocess.STDOUT, stdout=subprocess.PIPE, encoding='utf-8')
                output = proc.stdout
            test_bat_file = open(os.path.join(os.sep, basedir, str(reference_id)+'.log'), 'w')
            test_bat_file.writelines(str(output))
            test_bat_file.close()

            # read the output file in a string
            score_output = open(os.path.join(os.sep, basedir, str(reference_id)+'.out'), 'r').read()
            # refresh data from the node program
            data = open(os.path.join(os.sep, basedir, str(reference_id)+'.in'), 'r').read()

            # remove temp files
            remove_temp_files(reference_id, basedir)

            # create a session with a test and the candidate and store the results in there
            session_test_id = uuid.uuid4()
            with ITSRestAPIDB.session_scope(company_id) as qry_session:
                new_session = ITSRestAPIORMExtensions.ClientSession()
                new_session.ID = uuid.uuid4()
                new_session.GroupSessionID = '00000000-0000-0000-0000-000000000000'
                new_session.GroupID = '00000000-0000-0000-0000-000000000000'
                new_session.Description = 'Auto score ' + str(datetime.now()) + " " + reference_id
                new_session.Active = False
                new_session.PersonID = reference_id
                new_session.Status = 30
                new_session.EndedAt = datetime.now()
                qry_session.add(new_session)

                new_session_test = ITSRestAPIORMExtensions.ClientSessionTest()
                new_session_test.ID = session_test_id
                new_session_test.SessionID = new_session.ID
                new_session_test.PersID = reference_id
                new_session_test.TestID = identity
                new_session_test.TestLanguage = ""
                new_session_test.Scores = score_output
                new_session_test.Results = data
                new_session_test.Billed = False
                new_session_test.Status = 30
                # a norm that is not given is stored as the empty GUID (NormID columns are uuid)
                new_session_test.NormID1 = norm1 if norm1 != "" else EMPTY_GUID
                new_session_test.NormID2 = norm2 if norm2 != "" else EMPTY_GUID
                new_session_test.NormID3 = norm3 if norm3 != "" else EMPTY_GUID
                new_session_test.TestEnd = datetime.now()
                qry_session.add(new_session_test)

                # only add a new candidate when not there yet
                new_candidate = qry_session.query(ITSRestAPIORMExtensions.ClientPerson).filter(
                    ITSRestAPIORMExtensions.ClientPerson.ID == reference_id).first()
                candidate_added = new_candidate is None
                if new_candidate is None:
                    new_candidate = ITSRestAPIORMExtensions.ClientPerson()
                    new_candidate.ID = reference_id
                    new_candidate.EMail = 'AutoScore' + reference_id
                    new_candidate.Active = False
                    qry_session.add(new_candidate)

            # process the session and invoice
            sessionTestPostTrigger(company_id, user_id, session_test_id, langcode, langdir,
                                   credit_usage_source="External API ScoreTest")

            # CHG-001 (owner 2026-12-13): the scores are only returned when the test is paid for. Without credit the
            # stored session is removed again, so it cannot be paid for later and nothing is charged twice.
            with ITSRestAPIDB.session_scope(company_id) as qry_session:
                billed = qry_session.query(ITSRestAPIORMExtensions.ClientSessionTest.Billed,
                                           ITSRestAPIORMExtensions.ClientSessionTest.SessionID).filter(
                    ITSRestAPIORMExtensions.ClientSessionTest.ID == session_test_id).first()
                if billed is None or not billed[0]:
                    qry_session.query(ITSRestAPIORMExtensions.ClientSessionTest).filter(
                        ITSRestAPIORMExtensions.ClientSessionTest.ID == session_test_id).delete(synchronize_session=False)
                    if billed is not None:
                        qry_session.query(ITSRestAPIORMExtensions.ClientSession).filter(
                            ITSRestAPIORMExtensions.ClientSession.ID == billed[1]).delete(synchronize_session=False)
                    if candidate_added:
                        qry_session.query(ITSRestAPIORMExtensions.ClientPerson).filter(
                            ITSRestAPIORMExtensions.ClientPerson.ID == reference_id).delete(synchronize_session=False)
                    app_log.info('ScoreTest: test %s of company %s not scored, out of credits', identity, company_id)
                    return "Out of credits. A test can only be scored while there is credit left.", 403

            # return 200 with results
            response = app.response_class(
                response=score_output,
                status=200,
                mimetype='application/json'
            )
            return response

        except:
            err_lineno = str(traceback.format_exc()).split(",")[1]
            error_str =  "Error at line " + err_lineno + ":" + str(sys.exc_info()) + ''.join(traceback.format_stack())

            # remove the temp file
            remove_temp_files(reference_id, basedir)

            return "An error occured while processing your request " + error_str, 500
            # return error to the caller

def remove_temp_files(reference_id, basedir):
    if os.path.exists(os.path.join(os.sep, basedir, str(reference_id)+'.out')):
        os.remove(os.path.join(os.sep, basedir, str(reference_id)+'.out'))

    if os.path.exists(os.path.join(os.sep, basedir, str(reference_id) + '.in')):
        os.remove(os.path.join(os.sep, basedir, str(reference_id) + '.in'))

    if os.path.exists(os.path.join(os.sep, basedir, str(reference_id) + '.test')):
        os.remove(os.path.join(os.sep, basedir, str(reference_id) + '.test'))

    if os.path.exists(os.path.join(os.sep, basedir, str(reference_id) + '.bat')):
        os.remove(os.path.join(os.sep, basedir, str(reference_id) + '.bat'))

    if os.path.exists(os.path.join(os.sep, basedir, str(reference_id) + '.log')):
        os.remove(os.path.join(os.sep, basedir, str(reference_id) + '.log'))

def start_waitress():
    global waitress_thread, limiter
    init_app_log()

    # init compression for static files (see api_compression_enabled)
    if api_compression_enabled():
        compress.init_app(app)
        app_log.info('COMPRESS_API_RESPONSES is Y: responses are compressed by the API')

    # init rate limiter per browser id for 10 calls/sec
    default_limit = ITSRestAPISettings.get_setting_for_customer( "", "MAX_CALL_LIMIT", true, "") + " per second"
    app_log.info("Call rate limit set to %s", default_limit)
    # do NOT re-initialise the limiter object, instead use this hack to set the default limit. otherwise limits set on the decorator will not work
    limiter = Limiter(get_browser_id, app=app, storage_uri="memory://", default_limits_per_method=default_limit)
    limiter.init_app(app)

    waitress_thread = threading.current_thread()

    itrport = "443"
    try:
        itrport = str(os.environ['ITRPORT'])
    except:
        pass
    itrthreads = 25
    try:
        itrthreads = int(os.environ['ITRTHREADS'])
    except:
        pass
    itrqueue = 2500
    try:
        itrqueue = int(os.environ['ITRQUEUE'])
    except:
        pass

    connection_limit = 500
    try:
        connection_limit = int(os.environ['ITRCONNECTIONLIMIT'])
    except:
        pass

    app_log.info("Starting waitress server on port %s with %s threads and queue size of %s and connection limit %s.",
                 itrport, itrthreads, itrqueue, connection_limit)
    # CHG-001: the login link of CreateSession and RetrieveSession uses the scheme and host the visitor used. Behind
    # nginx these only arrive in X-Forwarded-Proto and X-Forwarded-Host, which waitress removes unless the proxy is
    # trusted. Only these two headers are taken over; the address of the caller (X-Forwarded-For) is not.
    serve(app.wsgi_app, threads=itrthreads, listen="*:" + itrport, backlog=itrqueue, connection_limit=connection_limit,
          trusted_proxy='*', trusted_proxy_headers={'x-forwarded-proto', 'x-forwarded-host'}, clear_untrusted_proxy_headers=True)

if __name__ == '__main__':
    start_waitress()