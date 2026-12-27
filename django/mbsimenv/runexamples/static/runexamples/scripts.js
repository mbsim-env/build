"use strict";

// example table
function initExampleTable(url) {
  var ret = initDatatable('exampleTable', url, [
    "example",
    "run",
    "time",
    "refTime",
    "guiTest",
    "ref",
    "webApp",
    "dep",
    "xmlOut",
  ], {
    'lengthMenu': [ [10, 25, 50, 100, -1], [10, 25, 50, 100, 'All'] ],
    'pageLength': 25,
    "order": [],
    "language": {
      "search": "Filter 'Example':",
    },
  });
  ret.on('draw', function() {
    if(window.location.href.endsWith("#coverage"))
      window.scrollTo(0, $("#coverage").offset().top);
  });
  return ret;
}

function changeRefUpdate(input, url, exampleName) {
  var exampleNameHTML=escapeHTML(exampleName);
  var noti=new Notification("<small>Pending save of '"+exampleNameHTML+"'</small>");
  ajaxCall(url, {
    // inData
    update: input.prop("checked")
  }, function() {
    // done
    noti.success("<small>Stored reference update for '"+exampleNameHTML+"'</small>");
  }, function(reason, msg) {
    // fail
    noti.fail(reason, "The new reference update state for the example '"+exampleNameHTML+"' was not stored.<br/>"+escapeHTML(msg));
  }, function() {
    // allways
    input.prop("disabled", false);
  });
}

// valgrind error table
function initValgrindErrorTable(url) {
  return initDatatable('valgrindErrorTable', url, [
    "kind",
    "detail",
  ], {
    'lengthMenu': [ [10, 25, 50, 100, 250, -1], [10, 25, 50, 100, 250, 'All'] ],
    'pageLength': 25,
    'order': [],
    "language": {
      "search": "Filter 'Kind':",
    },
    'drawCallback': function() {
      $("#valgrindErrorTable").children("tbody").first().children("tr").each(function() {
        var id=$(this).children("td").first().next().children("table").attr("id");
        if(id) {
          var url=$(this).children("td").first().next().children("table").attr("data-url");
          initValgrindStackTable(id, url);
        }
      });
    },
  });
}

// valgrind stack table
function initValgrindStackTable(id, url) {
  return initDatatable(id, url, [
    "fileLine",
    "function",
    "library",
  ], {
    'lengthMenu': [ [1, 2, 5, 10, 20, -1], [1, 2, 5, 10, 20, 'All'] ],
    'pageLength': 5,
    'ordering': false,
    'searching': false,
  });
}

// xmloutput table
function initXMLOutputTable(url) {
  return initDatatable('xmloutputTable', url, [
    "file",
    "result",
  ], {
    'lengthMenu': [ [10, 25, 50, 100, -1], [10, 25, 50, 100, 'All'] ],
    'pageLength': 25,
    'order': [],
    "language": {
      "search": "Filter 'XML File':",
    },
  });
}

// compareresult table
function initCompareResultTable(url) {
  return initDatatable('compareresultTable', url, [
    "h5file",
    "dataset",
    "label",
    "result",
  ], {
    'lengthMenu': [ [10, 25, 50, 100, -1], [10, 25, 50, 100, 'All'] ],
    'pageLength': 25,
    'order': [],
    "language": {
      "search": "Filter 'Dataset':",
    },
  });
}
