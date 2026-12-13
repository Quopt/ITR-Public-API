/*
 Copyright (C) 2018-2026 Quopt IT Services B.V.
 SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Quopt-Commercial

 This file is part of ITR (ITR-Public-API). It is dual licensed. You may use it
 under the terms of:
   - the GNU Affero General Public License, version 3, as published by the
     Free Software Foundation (see the LICENSE file), or
   - a commercial licence agreement with Quopt IT Services B.V. (see LICENSING.md).

 This program is distributed in the hope that it will be useful, but WITHOUT
 ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
 FOR A PARTICULAR PURPOSE. See the GNU Affero General Public License for details.

 This nodejs program takes the following parameters
  action=scoretest
  testid=id of the test to score
  candidate=reference id of the candidate
  user_id=user_id of the user (guid) logged in
  access_token=security token of the user logged in
  basedir=folder where the client side information is stored
*/

const vm = require('vm');
const process = require('process');
const fs = require("fs");
const path = require('path');

// first parse the command line parameters
let candidate="";
let basedir="";
let datadir="";
let norm1="";
let norm2="";
let norm3="";
let par_found_count=0;

// check if we have sufficient parameters to run
let commandline_args = process.argv.slice(2);
let current_arg = "";
for (let i=0; i < commandline_args.length; i++) {
    try {
        current_arg = commandline_args[i];
        current_arg = current_arg.split('=');

        switch (current_arg[0]) {
            case 'candidate' : candidate=current_arg[1]; break;
            case 'norm1' : norm1=current_arg[1]; break;
            case 'norm2' : norm2=current_arg[1]; break;
            case 'norm3' : norm3=current_arg[1]; break;
            case 'basedir' : basedir=current_arg[1]; break;
            case 'datadir' : datadir=current_arg[1]; break;
        }

        if ((current_arg[1].trim() != "") && (["candidate","basedir","datadir"].indexOf(current_arg[0]) >= 0)) par_found_count++;
    } catch (err) {}
}
if (par_found_count != 3) {
    console.log(`Incorrect parameters found. This nodejs program takes the following parameters 
  candidate=reference id of the candidate
  norm1=uuid of the first norm to apply
  norm2=uuid of the second norm to apply
  norm3=uuid of the third norm to apply
  datadir=folder where the in, test and out files are or will be stored
  basedir=folder where the client side information is stored`);
    process.exit(9);
}

const context={};
vm.createContext(context);

// read the javascript files from the basedir and add them to the context
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSBattery.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSCandidate.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSCandidateSession.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSCompanies.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSCreditUsages.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSGraph.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSReport.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSScript.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSTest.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSUsers.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'DataModel', 'ITSScreenTemplates.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'Support', 'ITSActions.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'Support', 'ITSControllers.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'Support', 'ITSHelpers.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'Support', 'ITSMessageBus.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'Support', 'ITSStatistics.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'Support', 'ITSTranslate.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'Support', 'ITS_UI.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'ITSScript', 'Support', 'simple-statistics.js'), 'utf8'); vm.runInContext(data, context);
var data = fs.readFileSync(path.join(basedir, 'js', 'datejs', 'date-en-029.js'), 'utf8'); vm.runInContext(data, context);
var data = `
           ITSInstance = {}
           ITSInstance.ID = newGuid();
           ITSInstance.companies = new ITSCompanies(ITSInstance);
           ITSInstance.users = new ITSUsers(ITSInstance);
           ITSInstance.tests = new ITSTests(ITSInstance);
           ITSInstance.candidates = new ITSCandidates(ITSInstance);
           ITSInstance.candidateSessions = new ITSCandidateSessions(ITSInstance);
           ITSInstance.batteries = new ITSBatteries(ITSInstance);
           ITSInstance.screenTemplates = new ITSScreenTemplates(ITSInstance);
           ITSInstance.reports = new ITSReports(ITSInstance);
           ITSInstance.graph = new ITSGraph(ITSInstance,ITSInstance);
           ITSInstance.translator = new ITSTranslator(ITSInstance);
           ITSInstance.hook = {};
           ITSInstance.MessageBus = new ITSMessageBus();
           ITSLanguage="en";
`;
vm.runInContext(data, context);

// now load the test definition in the context
var test_definition = fs.readFileSync(path.join(datadir, candidate + '.test'), 'utf8');
var test_data = fs.readFileSync(path.join(datadir, candidate + '.in'), 'utf8');

context.test_definition = test_definition;
//console.log(test_data);
context.test_data = JSON.parse(test_data);
context.norm1 = norm1;
context.norm2 = norm2;
context.norm3 = norm3;

// prepare test definition
vm.runInContext('temp_test = ITSInstance.tests.addNewTest();', context);
vm.runInContext('temp_scores = {};', context);
vm.runInContext('ITSJSONLoad(temp_test, test_definition, temp_test, ITSInstance, \'ITSTest\');', context);

// prepare dummy session, sessiontest and candidate
vm.runInContext('temp_session = ITSInstance.candidateSessions.newCandidateSession();', context);
vm.runInContext('temp_session_test = temp_session.newCandidateSessionTest(temp_test);', context);
vm.runInContext('temp_candidate = ITSInstance.candidates.newCandidate();', context);

// CHG-001 (RetrieveSession): optional <candidate>.sessiontest file with the stored PluginData and Scores of a
// session test. Then the session test is set up as the office does (ITSCandidateSessionTest.calculateScores):
// its own Scores and Results are the objects that are scored, and its PluginData is the stored one.
// Without the file (ScoreTest) nothing changes.
var session_test_file = path.join(datadir, candidate + '.sessiontest');
if (fs.existsSync(session_test_file)) {
    var stored_session_test = JSON.parse(fs.readFileSync(session_test_file, 'utf8'));
    context.stored_plugin_data = stored_session_test.PluginData || {};
    context.stored_scores = stored_session_test.Scores || {};
    vm.runInContext('temp_scores = stored_scores; temp_session_test.PluginData = stored_plugin_data; temp_session_test.Scores = temp_scores; temp_session_test.Results = test_data;', context);
}

// now rewrite the in file with the id's of the questions so the session can be properly loaded in the ITS later
var i, keys = Object.getOwnPropertyNames(context.test_data);
for (i = 0; i < keys.length; i += 1) {
    //console.log( keys[i], context.test_data[keys[i]] );
    vm.runInContext('temp_screen = temp_test.findScreenByName("'+keys[i]+'");', context);
    if (typeof context.temp_screen != "undefined") {
        //console.log(context.temp_screen.varName, context.temp_screen.id);
        context.test_data["__"+context.temp_screen.id]  = context.test_data[keys[i]];
        context.find_more = context.test_data[keys[i]];
        var j, keys_more = Object.getOwnPropertyNames(context.find_more);
        for (j = 0; j < keys_more.length; j += 1) {
            vm.runInContext('temp_screen_component = temp_screen.findComponentByComponentName("'+keys_more[j]+'");', context);
            if (typeof context.temp_screen_component != "undefined") {
                context.test_data["__"+context.temp_screen.id]["__"+context.temp_screen_component.id] = context.test_data[keys[i]][keys_more[j]];
            }
        }
        // temp_screen.findComponentByComponentName
    }
}

// score test ITSTest.prototype.scoreTest = function (session, sessionTest, candidate, results, scores, ITSInstance)
vm.runInContext('temp_test.scoreTest(temp_session,temp_session_test,temp_candidate,test_data, temp_scores , ITSInstance)', context);

vm.runInContext('norm1index = temp_test.findNormById(norm1);', context);
vm.runInContext('norm2index = temp_test.findNormById(norm2);', context);
vm.runInContext('norm3index = temp_test.findNormById(norm3);', context);

// CHG-001: a norm that is not in the test (any more) is skipped with a warning instead of stopping the program.
// The empty GUID means no norm, as in the office.
function norm_given(norm_id) {
    return norm_id != "" && norm_id != "00000000-0000-0000-0000-000000000000" && norm_id != "{00000000-0000-0000-0000-000000000000}";
}
if (norm_given(norm1)) {
    if (context.norm1index >= 0) {
        vm.runInContext('temp_test.norms[norm1index].normTest(temp_session,temp_session_test,temp_candidate,test_data, temp_scores , ITSInstance,1)', context);
    } else console.log('WARNING: Norm ' + norm1 + ' no longer exists');
}
if (norm_given(norm2)) {
    if (context.norm2index >= 0) {
        vm.runInContext('temp_test.norms[norm2index].normTest(temp_session,temp_session_test,temp_candidate,test_data, temp_scores , ITSInstance,2)', context);
    } else console.log('WARNING: Norm ' + norm2 + ' no longer exists');
}
if (norm_given(norm3)) {
    if (context.norm3index >= 0) {
        vm.runInContext('temp_test.norms[norm3index].normTest(temp_session,temp_session_test,temp_candidate,test_data, temp_scores , ITSInstance,3)', context);
    } else console.log('WARNING: Norm ' + norm3 + ' no longer exists');
}

//console.log(context.temp_scores);//, context.temp_test.scales[1]);
//console.log(context.norm2, context.norm2index)
// removed debug line
//console.log(context.X, context.X.normColumnValues.length, context.temp_scores["__"+context.temp_test.scales[1].id]);

fs.writeFileSync(path.join(datadir, candidate + '.out'), JSON.stringify(context.temp_scores), 'utf8')

fs.writeFileSync(path.join(datadir, candidate + '.in'), JSON.stringify(context.test_data), 'utf8')
