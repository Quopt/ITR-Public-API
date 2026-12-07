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

# create a new test session with the test indicated and the norms requested
@app.route('/GetURLForPublicTest')
def get_url_for_public_test():
    company_id = request.headers['CompanyID']
    user_id = request.headers['UserID']
    external_api_token = request.headers['ExternalAPIToken']
    test_id = request.headers['TestID']
    reference_id = request.headers['ReferenceID']

    #optional headers
    try:
        norm_id_1 = "{00000000-0000-0000-0000-000000000000}"
        norm_id_1 = request.headers['NormID1']
    except:
        pass
    try:
        norm_id_2 = "{00000000-0000-0000-0000-000000000000}"
        norm_id_2 = request.headers['NormID2']
    except:
        pass
    try:
        norm_id_3 = "{00000000-0000-0000-0000-000000000000}"
        norm_id_3 = request.headers['NormID3']
    except:
        pass
    try:
        group_reference_id = "{00000000-0000-0000-0000-000000000000}"
        group_reference_id = request.headers['GroupReferenceID']
    except:
        pass
    try:
        session_description = "Session " + datetime.now().strftime("%B %d, %Y, %H:%M:%S")
        session_description = request.headers['Description']
    except:
        pass
    try:
        language = ""
        language = request.headers['Language']
    except:
        pass

    # check if the combination of company id, user id and external API token is correct. If not then return a forbidden
    # the external API key is in the PluginData field
    with ITSRestAPIDB.session_scope(company_id) as session:
        external_manager = session.query(ITSRestAPIORMExtensions.SecurityUser).filter(
            ITSRestAPIORMExtensions.SecurityUser.CompanyID == company_id).filter(
            ITSRestAPIORMExtensions.SecurityUser.ID == user_id).first()

        external_api_token_from_user = ""
        try:
            if external_manager is not None and external_manager.IsOfficeUser :
              external_api_token_from_user = json.loads(external_manager.PluginData)["ExternalAPIKey"]
        except:
            pass

        if external_api_token_from_user == external_api_token and external_api_token_from_user != "" and external_api_token_from_user != "undefined":
            # check if the External Test user exists with Email = "external_user_itr365.com"
            # if not add it
            hashed_password = hashlib.sha512(
                (str(uuid.uuid4()) + str(uuid.uuid4())).encode('utf-8')).hexdigest()
            external_test_testrun_user = session.query(ITSRestAPIORMExtensions.ClientPerson).filter(
                ITSRestAPIORMExtensions.ClientPerson.EMail == "external_user_itr365.com").first()
            if external_test_testrun_user is None:
                external_test_testrun_user = ITSRestAPIORMExtensions.ClientPerson()

                external_test_testrun_user.ID = uuid.uuid4()
                external_test_testrun_user.CompanyID = company_id
                external_test_testrun_user.IsOfficeUser = False
                external_test_testrun_user.EMail = "external_user_itr365.com"
                external_test_testrun_user.Password = hashed_password
                external_test_testrun_user.Active = True
                external_test_testrun_user.IsTestTakingUser = True
                session.add(external_test_testrun_user)

                with ITSRestAPIDB.session_scope("") as mastersession:
                    master_test_testrun_user = mastersession.query(ITSRestAPIORMExtensions.SecurityUser).filter(
                        ITSRestAPIORMExtensions.SecurityUser.Email == "external_user_itr365.com").filter(
                        ITSRestAPIORMExtensions.SecurityUser.CompanyID == company_id).delete()

            with ITSRestAPIDB.session_scope("") as mastersession:
                master_test_testrun_user = mastersession.query(ITSRestAPIORMExtensions.SecurityUser).filter(
                    ITSRestAPIORMExtensions.SecurityUser.Email == "external_user_itr365.com").filter(
                    ITSRestAPIORMExtensions.SecurityUser.CompanyID == company_id).first()
                if master_test_testrun_user is None:
                    #create the login for this external user
                    master_external_test_testrun_user = ITSRestAPIORMExtensions.SecurityUser()

                    master_external_test_testrun_user.ID = external_test_testrun_user.ID
                    master_external_test_testrun_user.CompanyID = company_id
                    master_external_test_testrun_user.IsOfficeUser = False
                    master_external_test_testrun_user.Email = "external_user_itr365.com"
                    master_external_test_testrun_user.UserName = "external_user_itr365.com"
                    master_external_test_testrun_user.Password = hashed_password
                    master_external_test_testrun_user.Active = True
                    master_external_test_testrun_user.IsTestTakingUser = True
                    mastersession.add(master_external_test_testrun_user)
            external_test_testrun_user.UserName = "external_user_itr365.com"

            # now check if the session exists
            # if it does not exist create it
            external_test_testrun_session = session.query(ITSRestAPIORMExtensions.ClientSession).filter(
                ITSRestAPIORMExtensions.ClientSession.ID == reference_id).first()
            if external_test_testrun_session is None:
                external_test_testrun_session = ITSRestAPIORMExtensions.ClientSession()
                external_test_testrun_session.ID = reference_id
                external_test_testrun_session.Active = True
                external_test_testrun_session.SessionType = 0
                external_test_testrun_session.Status = 10
                external_test_testrun_session.SessionState = "Ready"
                external_test_testrun_session.AllowedStartDateTime = datetime.now()
                external_test_testrun_session.AllowedEndDateTime = datetime(2100, 1, 1)
                external_test_testrun_session.PersonID = external_test_testrun_user.ID
                external_test_testrun_session.GroupID = group_reference_id
                external_test_testrun_session.GroupSessionID = "{00000000-0000-0000-0000-000000000000}"
                external_test_testrun_session.ManagedByUserID = external_manager.ID
                session.add(external_test_testrun_session)
            external_test_testrun_session.Description = session_description

            # check if this test is in the session
            # if it is not in the session then add it
            # this way you can create a single session with multiple tests if you really want that
            external_test_testrun_session_test = session.query(ITSRestAPIORMExtensions.ClientSessionTest).filter(
                ITSRestAPIORMExtensions.ClientSessionTest.SessionID == reference_id).filter(
                ITSRestAPIORMExtensions.ClientSessionTest.TestID == test_id).first()
            if external_test_testrun_session_test is None:
                external_test_testrun_session_test = ITSRestAPIORMExtensions.ClientSessionTest()
                external_test_testrun_session_test.ID = uuid.uuid4()
                external_test_testrun_session_test.TestID = test_id
                external_test_testrun_session_test.Status = 10
                external_test_testrun_session_test.HowTheTestIsTaken = 10
                external_test_testrun_session_test.NormID1 = norm_id_1
                external_test_testrun_session_test.NormID2 = norm_id_2
                external_test_testrun_session_test.NormID3 = norm_id_3
                external_test_testrun_session_test.Scores = "{}"
                external_test_testrun_session_test.Results = "{}"
                external_test_testrun_session_test.PersID = external_test_testrun_user.ID
                external_test_testrun_session_test.SessionID = reference_id
                external_test_testrun_session_test.TestLanguage = ""
                session.add(external_test_testrun_session_test)

            # check if a login token exists for this user
            # if there already is an active token for this ReferenceID then return that token
            token = ITSRestAPILogin.create_session_token("external_user_itr365.com", company_id,
                                                         ITSRestAPILogin.LoginTokenType.regular_session)

            lang_string = ""
            if language != "":
                lang_string = "&Lang="+language
            if external_test_testrun_session.Status < 30:
                return "?TestTakingOnly=Y&Token=" + token + "&CompanyID=" + company_id + lang_string, 200
            else:
                return "?TestTakingOnly=Y&Token=" + token + "&CompanyID=" + company_id + lang_string, 204
        else:
            return "The external API token for this user_id does not exist or is not correct", 403

# create a new test session with the test indicated and the norms requested
@app.route('/GetURLForViewingResults')
def get_url_for_viewing_results():
    company_id = request.headers['CompanyID']
    user_id = request.headers['UserID']
    external_api_token = request.headers['ExternalAPIToken']
    reference_id = request.headers['ReferenceID']
    # the path is always Session but can be set to any supported path
    try:
        jump_path = "Session"
        jump_path = request.headers['Path']
    except:
        pass
    try:
        language = ""
        language = request.headers['Language']
    except:
        pass

    # check if the combination of company id, user id and external API token is correct. If not then return a forbidden
    # the external API key is in the PluginData field
    with ITSRestAPIDB.session_scope(company_id) as session:
        external_manager = session.query(ITSRestAPIORMExtensions.SecurityUser).filter(
            ITSRestAPIORMExtensions.SecurityUser.CompanyID == company_id).filter(
            ITSRestAPIORMExtensions.SecurityUser.ID == user_id).first()

        external_api_token_from_user = ""
        try:
            if external_manager is not None and external_manager.IsOfficeUser:
                external_api_token_from_user = json.loads(external_manager.PluginData)["ExternalAPIKey"]
        except:
            pass

        if external_api_token_from_user == external_api_token and external_api_token_from_user != "" and external_api_token_from_user != "undefined":
            # create a new token and return that
            token = ITSRestAPILogin.create_session_token( external_manager.Email , company_id,
                                                         ITSRestAPILogin.LoginTokenType.regular_session)

            lang_string = ""
            if language != "":
                lang_string = "&Lang="+language
            return "?Token=" + token + "&CompanyID=" + company_id + "&SessionID=" + reference_id + "&Path=" + jump_path, 200
        else:
            return "The external API token for this user_id does not exist or is not correct", 403

@app.route('/ScoreTest/<identity>')
def score_test(identity):
    company_id = uuid.UUID(request.headers['CompanyID'])
    user_id = uuid.UUID(request.headers['UserID'])
    external_api_token = request.headers['ExternalAPIToken']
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

    if ITSExternalToken.check_external_token(company_id, user_id, external_api_token):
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
                new_session_test.NormID1 = norm1
                new_session_test.NormID2 = norm2
                new_session_test.NormID3 = norm3
                new_session_test.TestEnd = datetime.now()
                qry_session.add(new_session_test)

                # only add a new candidate when not there yet
                new_candidate = qry_session.query(ITSRestAPIORMExtensions.ClientPerson).filter(
                    ITSRestAPIORMExtensions.ClientPerson.ID == reference_id).first()
                if new_candidate is None:
                    new_candidate = ITSRestAPIORMExtensions.ClientPerson()
                    new_candidate.ID = reference_id
                    new_candidate.EMail = 'AutoScore' + reference_id
                    new_candidate.Active = False
                    qry_session.add(new_candidate)

            # process the session and invoice
            sessionTestPostTrigger(company_id, user_id, session_test_id, langcode, langdir)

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

    else:
        return "The external API token for this user_id does not exist or is not correct", 403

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
    serve(app.wsgi_app, threads=itrthreads, listen="*:" + itrport, backlog=itrqueue, connection_limit=connection_limit)

if __name__ == '__main__':
    start_waitress()