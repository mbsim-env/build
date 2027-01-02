import django
import django.shortcuts
from django.views.decorators.http import require_POST, require_safe
import django.utils.html
import django.utils.safestring
import runexamples
import base.views
import base.helper
import functools
import json
import urllib
import math
import os
import datetime
import requests

# maps the current url to the proper run id url (without forwarding to keep the URL in the browser)
@require_safe
def currentBuildtype(request, buildtype):
  run=runexamples.models.Run.objects.getCurrent(buildtype)
  return Run.as_view()(request, id=run.id)
@require_safe
def currentBuildtypeBranch(request, buildtype, fmatvecBranch, hdf5serieBranch, openmbvBranch, mbsimBranch):
  run=runexamples.models.Run.objects.getCurrent(buildtype, fmatvecBranch, hdf5serieBranch, openmbvBranch, mbsimBranch)
  return Run.as_view()(request, id=run.id)

# the examples page
class Run(base.views.Base):
  template_name='runexamples/run.html'
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    # prepare the cache for github access
    self.gh=base.helper.GithubCache(request)
    # the dataset of the examplerun
    self.run=runexamples.models.Run.objects.get(id=self.kwargs["id"])

  def dispatch(self, request, *args, **kwargs):
    if request.method not in ("GET", "HEAD"):
      return self.http_method_not_allowed(request, *args, **kwargs)
    if "next" in self.request.GET:
      return django.shortcuts.redirect('runexamples:run', self.run.getNext().id)
    if "previous" in self.request.GET:
      return django.shortcuts.redirect('runexamples:run', self.run.getPrevious().id)
    if "current" in self.request.GET:
      if self.run.build_run:
        return django.shortcuts.redirect('runexamples:current_buildtype_branch', self.run.buildType,
                 self.run.build_run.fmatvecBranch, self.run.build_run.hdf5serieBranch,
                 self.run.build_run.openmbvBranch, self.run.build_run.mbsimBranch)
      else:
        return django.shortcuts.redirect('runexamples:current_buildtype', self.run.buildType)
    return super().dispatch(request, *args, **kwargs)

  def get_context_data(self, **kwargs):
    context=super().get_context_data(**kwargs)
    context["navbar"]["buildsystem"]=True

    # check if this examplerun is the current (last one)
    isCurrent=self.run.getCurrent().id==self.run.id

    context['run']=self.run
    context['runExecutor']=base.helper.getExecutorHTML(self.run.executor)
    context['runBuildTypeIcon']=base.helper.buildTypeIcon(self.run.buildType)
    context['repoList']=["fmatvec", "hdf5serie", "openmbv", "mbsim"]
    # the checkboxes for refernece update are enabled for the current runexample and when the logged in user has the rights to do so
    context["enableUpdate"]=isCurrent and (self.gh.getUserInMbsimenvOrg(base.helper.GithubCache.viewTimeout) or base.helper.isLocalUser(self.request)) and \
                            self.run.buildType=="linux64-dailydebug" and \
                            self.run.build_run is not None and \
                            self.run.build_run.fmatvecBranch=="master" and self.run.build_run.hdf5serieBranch=="master" and \
                            self.run.build_run.openmbvBranch=="master" and self.run.build_run.mbsimBranch=="master"

    if self.run.build_run is not None:
      if self.run.build_run.fmatvecUpdateCommitID!="" and self.run.build_run.hdf5serieUpdateCommitID!="" and \
         self.run.build_run.openmbvUpdateCommitID!="" and self.run.build_run.mbsimUpdateCommitID!="":
        allBuildTypesPerSHA=list(runexamples.models.Run.objects.filter(
              build_run__fmatvecUpdateCommitID=self.run.build_run.fmatvecUpdateCommitID,
              build_run__hdf5serieUpdateCommitID=self.run.build_run.hdf5serieUpdateCommitID,
              build_run__openmbvUpdateCommitID=self.run.build_run.openmbvUpdateCommitID,
              build_run__mbsimUpdateCommitID=self.run.build_run.mbsimUpdateCommitID).\
              exclude(id=self.run.id).values("buildType", "id", "startTime").distinct())
        allBuildTypesPerSHAMap={}
        for cur in allBuildTypesPerSHA:
          curBuildType=cur["buildType"]
          curStartTime=cur["startTime"]
          if curBuildType not in allBuildTypesPerSHAMap:
            cur["icon"]=base.helper.buildTypeIcon(curBuildType)
            allBuildTypesPerSHAMap[curBuildType]=cur
          if curBuildType in allBuildTypesPerSHAMap and curStartTime>allBuildTypesPerSHAMap[curBuildType]["startTime"]:
            allBuildTypesPerSHAMap[curBuildType]["startTime"]=curStartTime
            allBuildTypesPerSHAMap[curBuildType]["id"]=cur["id"]
        allBuildTypesPerSHA=list(map(lambda x: allBuildTypesPerSHAMap[x], allBuildTypesPerSHAMap))
      else:
        allBuildTypesPerSHA=None
      if self.run.build_run.fmatvecBranch!="" and self.run.build_run.hdf5serieBranch!="" and \
         self.run.build_run.openmbvBranch!="" and self.run.build_run.mbsimBranch!="":
        allBuildTypesPerBranch=list(runexamples.models.Run.objects.filter(
              build_run__fmatvecBranch=self.run.build_run.fmatvecBranch,
              build_run__hdf5serieBranch=self.run.build_run.hdf5serieBranch,
              build_run__openmbvBranch=self.run.build_run.openmbvBranch,
              build_run__mbsimBranch=self.run.build_run.mbsimBranch).\
              exclude(id=self.run.id).values("buildType").distinct())
        for bt in allBuildTypesPerBranch:
          bt["icon"]=base.helper.buildTypeIcon(bt["buildType"])
      else:
        allBuildTypesPerBranch=None
      context["allBuildTypesPerSHA"]=allBuildTypesPerSHA
      context["allBuildTypesPerBranch"]=allBuildTypesPerBranch
    else:
      context["allBuildTypesPerSHA"]=None
      context["allBuildTypesPerBranch"]=None

    return context

# handle ajax request to set example reference updates
@require_POST
def refUpdate(request, exampleName):
  # prepare the cache for github access
  gh=base.helper.GithubCache(request)
  # if not logged in or not the appropriate right then return a http error
  if not gh.getUserInMbsimenvOrg(base.helper.GithubCache.changesTimeout) and not base.helper.isLocalUser(request):
    return django.http.HttpResponseForbidden()
  # get the request data as json
  req=json.loads(request.body)
  # find the example on the the reference should be updated or create it
  try:
    ex=runexamples.models.ExampleStatic.objects.get(exampleName=urllib.parse.unquote(exampleName))
  except runexamples.models.ExampleStatic.DoesNotExist:
    ex=runexamples.models.ExampleStatic()
    ex.exampleName=urllib.parse.unquote(exampleName)
  # set the new update flag according the json data
  ex.update=req["update"]
  # save the dataset and return
  ex.save()
  return django.http.HttpResponse()

# response to ajax requests of the examples datatable
class DataTableExample(base.views.DataTable):
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.run=runexamples.models.Run.objects.get(id=self.kwargs["run_id"])
    self.isCurrent=self.run.getCurrent().id==self.run.id
    self.allowedUser=self.gh.getUserInMbsimenvOrg(base.helper.GithubCache.viewTimeout) or base.helper.isLocalUser(request)

  # return the queryset to display [required]
  @functools.lru_cache(maxsize=1)
  def queryset(self):
    return self.run.examples

  # return the field name in the dataset using for search/filter [required]
  def searchField(self):
    return "exampleName"

  # column visibility (all columns but be defined)
  def columnsVisibility(self):
    query=self.queryset().aggregate(
      run=django.db.models.Count("runResult"),
      time=django.db.models.Count("time"),
      guiTestHdf5serie=django.db.models.Count("guiTestHdf5serieOK"),
      guiTestOpenmbv=django.db.models.Count("guiTestOpenmbvOK"),
      guiTestMbsimgui=django.db.models.Count("guiTestMbsimguiOK"),
      ref=django.db.models.Count("resultFiles"),
      webAppHdf5serie=django.db.models.Count(django.db.models.Case(django.db.models.When(
        webappHdf5serie=True, then=django.db.models.Value(1)))),
      webAppOpenmbv=django.db.models.Count(django.db.models.Case(django.db.models.When(
        webappOpenmbv=True, then=django.db.models.Value(1)))),
      webAppMbsimgui=django.db.models.Count(django.db.models.Case(django.db.models.When(
        webappMbsimgui=True, then=django.db.models.Value(1)))),
      dep=django.db.models.Count("deprecatedNr"),
      xmlOut=django.db.models.Count("xmlOutputs"),
    )

    vis={}
    vis["example"]=True
    vis["run"]=query["run"]>0
    vis["time"]=query["time"]>0
    vis["refTime"]=runexamples.models.ExampleStatic.objects.filter(
                   exampleName__in=self.queryset().values_list('exampleName', flat=True)).count()>0
    vis["guiTest"]=query["guiTestHdf5serie"]+query["guiTestOpenmbv"]+query["guiTestMbsimgui"]>0
    vis["ref"]=query["ref"]>0
    vis["webApp"]=query["webAppHdf5serie"]+query["webAppOpenmbv"]+query["webAppMbsimgui"]>0 and \
                  self.run.build_run is not None and bool(self.run.build_run.distributionFile) and \
                  self.run.build_run.buildType.startswith("linux64")
    vis["dep"]=query["dep"]>0
    vis["xmlOut"]=query["xmlOut"]>0
    return vis

  # return the field name in the dataset using for search/filter [optional]
  def rowClass(self, ds):
    return "text-muted" if ds.willFail else ""

  # get the static example dataset corresponding to this dataset
  def getStaticDS(self, ds):
    try:
      return runexamples.models.ExampleStatic.objects.get(exampleName=ds.exampleName)
    except runexamples.models.ExampleStatic.DoesNotExist:
      return None

  # get the reference time of the static dataset
  def getRefTime(self, ds):
    dsStatic=self.getStaticDS(ds)
    if dsStatic is None:
      return None
    return dsStatic.refTime

  # return the "data", "sort key" and "class" for columns ["data":required; "sort key" and "class":optional]

  def colData_example(self, ds):
    return base.helper.tooltip(ds.exampleName, "runexamples/Example: id=%d"%(ds.id))
  def colSortKey_example(self, ds):
    return ds.exampleName
  def colClass_example(self, ds):
    return "text-break"

  def _valgrindDropdown(self, ds, programTypePrefix):
    ret=""
    if ds.valgrinds.filter(programType__startswith=programTypePrefix).count()>0:
      ret+='''<div class="dropdown">
                <button class="btn btn-secondary btn-xs" type="button" data-toggle="dropdown">valgrind <i class="fa-solid fa-caret-down"></i></button>
                <div class="dropdown-menu">'''
      for vg in ds.valgrinds.filter(programType__startswith=programTypePrefix):
        valgrindNrErrors=runexamples.models.Valgrind.objects.get(id=vg.id).errorsErrors
        valgrindNrWarnings=runexamples.models.Valgrind.objects.get(id=vg.id).errorsWarnings
        ret+='<a class="dropdown-item" href="{}">{}:<span class="text-success">{}</span><span class="text-{}">{}</span><span class="text-{}">{}</span></a>'.\
          format(
            django.urls.reverse('runexamples:valgrind', args=[vg.id]), # href
            django.utils.html.escape(vg.programType[len(programTypePrefix):]), # program name
            '&nbsp;OK' if valgrindNrErrors==0 and valgrindNrWarnings==0 else "", # ok text
            "success" if valgrindNrErrors==0 else "danger", # text error color
            '&nbsp;<span class="badge badge-danger">%d</span>&nbsp;errors'%(valgrindNrErrors) if valgrindNrErrors>0 else "", # error text
            "success" if valgrindNrWarnings==0 else "warning", # text warn color
            '&nbsp;<span class="badge badge-warning">%d</span>&nbsp;warnings'%(valgrindNrWarnings) if valgrindNrWarnings>0 else "" # warn text
          )
      ret+='</div></div>'
    return ret

  def colData_run(self, ds):
    if ds.runResult==runexamples.models.Example.RunResult.PASSED:
      icon='<span class="text-success"><i class="fa-solid fa-check"></i></span>'
      text="passed"
    elif ds.runResult==runexamples.models.Example.RunResult.WARNING:
      icon='<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>'
      text="other failure"
    elif ds.runResult==runexamples.models.Example.RunResult.FAILED:
      icon='<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>'
      text="failed"
    else:
      icon=""
      text=""
    url=django.urls.reverse('base:textFieldFromDB', args=["runexamples", "Example", ds.id, "runOutput"])
    ret='%s&nbsp;<a href="%s">%s</a>'%(icon, url, text)
    ret+=self._valgrindDropdown(ds, "example_")
    return ret
  def colSortKey_run(self, ds):
    if ds.willFail: return 2
    if ds.runResult is None: return 1
    return int(-ds.runResult)
  def colClass_run(self, ds):
    return "table-success" if ds.runResult==runexamples.models.Example.RunResult.PASSED and not ds.willFail or \
                              ds.runResult!=runexamples.models.Example.RunResult.PASSED and ds.willFail else "table-danger"

  def colData_time(self, ds):
    return str(datetime.timedelta(seconds=round(ds.time.total_seconds()))) if ds.time is not None else ""
  def colSortKey_time(self, ds):
    return ds.time.total_seconds() if ds.time is not None else 1.0e50
  def colClass_time(self, ds):
    if self.getRefTime(ds) is None or ds.time is None or ds.time <= self.getRefTime(ds)*1.1:
      return "table-success"
    else:
      return "table-warning"

  def colData_refTime(self, ds):
    return str(datetime.timedelta(seconds=round(self.getRefTime(ds).total_seconds()))) if self.getRefTime(ds) is not None else ""
  def colSortKey_refTime(self, ds):
    return self.getRefTime(ds).total_seconds() if self.getRefTime(ds) is not None else 1.0e50

  def colData_guiTest(self, ds):
    ret=""
    url=django.urls.reverse('base:textFieldFromDB', args=["runexamples", "Example", ds.id, "guiTestOpenmbvOutput"])
    vis="visible" if ds.guiTestOpenmbvOK is not None else "hidden"
    ok="success" if ds.guiTestOpenmbvOK==runexamples.models.Example.GUITestResult.PASSED else ("warning" if ds.guiTestOpenmbvOK==runexamples.models.Example.GUITestResult.WARNING or ds.willFail else "danger")
    img=django.templatetags.static.static("base/openmbv.svg")
    ret+='<a href="%s"><button type="button" style="visibility:%s;" class="btn btn-%s btn-xs">'%(url, vis, ok)+\
           '<img src="%s" alt="ombv"/></button></a>&nbsp;'%(img)
    url=django.urls.reverse('base:textFieldFromDB', args=["runexamples", "Example", ds.id, "guiTestHdf5serieOutput"])
    vis="visible" if ds.guiTestHdf5serieOK is not None else "hidden"
    ok="success" if ds.guiTestHdf5serieOK==runexamples.models.Example.GUITestResult.PASSED else ("warning" if ds.guiTestHdf5serieOK==runexamples.models.Example.GUITestResult.WARNING or ds.willFail else "danger")
    img=django.templatetags.static.static("base/h5plotserie.svg")
    ret+='<a href="%s"><button type="button" style="visibility:%s;" class="btn btn-%s btn-xs">'%(url, vis, ok)+\
           '<img src="%s" alt="h5p"/></button></a>&nbsp;'%(img)
    url=django.urls.reverse('base:textFieldFromDB', args=["runexamples", "Example", ds.id, "guiTestMbsimguiOutput"])
    vis="visible" if ds.guiTestMbsimguiOK is not None else "hidden"
    ok="success" if ds.guiTestMbsimguiOK==runexamples.models.Example.GUITestResult.PASSED else ("warning" if ds.guiTestMbsimguiOK==runexamples.models.Example.GUITestResult.WARNING or ds.willFail else "danger")
    img=django.templatetags.static.static("base/mbsimgui.svg")
    ret+='<a href="%s"><button type="button" style="visibility:%s;" class="btn btn-%s btn-xs">'%(url, vis, ok)+\
           '<img src="%s" alt="gui"/></button></a>'%(img)
    ret+=self._valgrindDropdown(ds, "guitest_")
    return ret
  def colSortKey_guiTest(self, ds):
    m={None:                                                 0,
       runexamples.models.Example.RunResult.PASSED:        100,
       runexamples.models.Example.RunResult.FAILED:      10000,
       runexamples.models.Example.RunResult.WARNING:  10000000}
    sort = -(m[ds.guiTestOpenmbvOK]+m[ds.guiTestHdf5serieOK]+m[ds.guiTestMbsimguiOK])
    if ds.willFail:
      sort /= 2
    return sort

  def colData_ref(self, ds):
    refUrl=django.urls.reverse('runexamples:compareresult', args=[ds.id])
    updateUrl=django.urls.reverse('runexamples:ref_update', args=[urllib.parse.quote(ds.exampleName, safe="")])
    dsStatic=self.getStaticDS(ds)
    checked='checked="checked"' if dsStatic is not None and dsStatic.update else ""
    refCheckbox='<span class="float-right">[<input type="checkbox" onClick="changeRefUpdate($(this), \'%s\', \'%s\');" %s/>]</span>'%\
                (django.utils.html.escapejs(updateUrl), django.utils.html.escapejs(ds.exampleName), checked) \
                if self.isCurrent and self.allowedUser and \
                   self.run.buildType=="linux64-dailydebug" and \
                   self.run.build_run.fmatvecBranch=="master" and self.run.build_run.hdf5serieBranch=="master" and \
                   self.run.build_run.openmbvBranch=="master" and self.run.build_run.mbsimBranch=="master" else ""
    if ds.resultFiles.count()==0:
      ret='<span class="float-left"><span class="text-warning">%s</span>&nbsp;no reference</span>%s'%\
          ('<i class="fa-solid fa-triangle-exclamation"></i>', refCheckbox)
    elif ds.resultsFailed==0:
      ret='<span class="float-left"><span class="text-success">%s</span>&nbsp;<a href="%s">passed '\
          '</a></span>'%('<i class="fa-solid fa-check"></i>', refUrl)
    else:
      ret='<span class="float-left"><span class="text-danger">%s</span>&nbsp;<a href="%s">failed '\
          '<span class="badge badge-secondary">%d</span></a></span>%s'%\
          ('<i class="fa-solid fa-circle-exclamation"></i>', refUrl, ds.resultsFailed, refCheckbox)
    return ret
  def colClass_ref(self, ds):
    if ds.resultFiles.count()==0:
      return 'table-warning'
    elif ds.resultsFailed==0:
      return 'table-success'
    else:
      return 'table-danger'
  def colSortKey_ref(self, ds):
    if ds.resultFiles.count()==0:
      return -0
    elif ds.resultsFailed==0:
      return -1
    else:
      return -2

  def colData_webApp(self, ds):
    if self.run.build_run is None:
      return ""
    ret=""
    addLink=True if self.allowedUser else False
    enabled="" if addLink else 'disabled="disabled"'
    notLoggedInTooltipAttr=' data-toggle="tooltip" data-placement="bottom" title="You need to be logged in to start the web app!"' \
                           if not addLink else ""

    def webappArgs(prog):
      return {"buildRunID": self.run.build_run.id, "buildRunStartTime": self.run.build_run.startTime.strftime('%Y-%m-%dT%H:%M:%S%z'),
              "mbsimBranch": self.run.build_run.mbsimUpdateCommitID,
              "exampleName": ds.exampleName, "prog": prog}
    url=django.urls.reverse('service:webapp')+"?"+urllib.parse.urlencode(webappArgs("openmbv"))
    vis="visible" if ds.webappOpenmbv else "hidden"
    img=django.templatetags.static.static("base/openmbv.svg")
    ret+=('<a href="%s">'%(url) if addLink else "") +\
         '<button %s type="button" class="btn btn-outline-primary btn-xs" style="visibility:%s;"%s>'\
         '<img src="%s" alt="ombv"/></button>'%(enabled, vis, notLoggedInTooltipAttr, img)+('</a>' if addLink else "")+'&nbsp;'

    url=django.urls.reverse('service:webapp')+"?"+urllib.parse.urlencode(webappArgs("h5plotserie"))
    vis="visible" if ds.webappHdf5serie else "hidden"
    img=django.templatetags.static.static("base/h5plotserie.svg")
    ret+=('<a href="%s">'%(url) if addLink else "")+\
         '<button %s type="button" class="btn btn-outline-primary btn-xs" style="visibility:%s;"%s>'\
         '<img src="%s" alt="h5p"/></button>'%(enabled, vis, notLoggedInTooltipAttr, img)+('</a>' if addLink else "")+'&nbsp;'

    url=django.urls.reverse('service:webapp')+"?"+urllib.parse.urlencode(webappArgs("mbsimgui"))
    vis="visible" if ds.webappMbsimgui else "hidden"
    img=django.templatetags.static.static("base/mbsimgui.svg")
    ret+=('<a href="%s">'%(url) if addLink else "")+\
         '<button %s type="button" class="btn btn-outline-primary btn-xs" style="visibility:%s;"%s>'\
         '<img src="%s" alt="gui"/></button>'%(enabled, vis, notLoggedInTooltipAttr, img)+('</a>' if addLink else "")

    return ret
  def colSortKey_webApp(self, ds):
    return -(ds.webappOpenmbv+ds.webappHdf5serie+ds.webappMbsimgui)

  def colData_dep(self, ds):
    if ds.deprecatedNr is not None and ds.deprecatedNr>0:
      url=django.urls.reverse('base:textFieldFromDB', args=["runexamples", "Example", ds.id, "runOutput"])
      return '<i class="fa-solid fa-triangle-exclamation"></i>&nbsp;<a href="%s"><span class="badge badge-secondary">%d</span> found</a></td>'%\
        (url, ds.deprecatedNr)
    else:
      return '<span class="text-success"><i class="fa-solid fa-check"></i></span>&nbsp;none'
  def colClass_dep(self, ds):
    if ds.deprecatedNr is not None and ds.deprecatedNr>0:
      return 'table-warning'
    else:
      return 'table-success'
  def colSortKey_dep(self, ds):
    return -ds.deprecatedNr if ds.deprecatedNr is not None else 0

  def colData_xmlOut(self, ds):
    nrAll=ds.xmlOutputs.count()
    if nrAll==0:
      return ""
    nrFailed=ds.xmlOutputs.filterFailed().count()
    if nrFailed==0:
      icon='<span class="text-success"><i class="fa-solid fa-check"></i></span>'
      text="valid"
      nr=nrAll
    else:
      icon='<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>'
      text="failed"
      nr=nrFailed
    url=django.urls.reverse('runexamples:xmloutput', args=[ds.id])
    return '%s&nbsp;<a href="%s">%s<span class="badge badge-secondary">%d</span></a>'%(icon, url, text, nr)
  def colClass_xmlOut(self, ds):
    if ds.xmlOutputs.count()==0:
      return ""
    if ds.xmlOutputs.filterFailed().count()==0:
      return 'table-success'
    else:
      return 'table-danger'
  def colSortKey_xmlOut(self, ds):
    return ds.xmlOutputs.filterFailed().count()==0

class Valgrind(base.views.Base):
  template_name='runexamples/valgrind.html'
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.valgrind=runexamples.models.Valgrind.objects.get(id=self.kwargs["id"])
    self.example=self.valgrind.example
  def dispatch(self, request, *args, **kwargs):
    if request.method not in ("GET", "HEAD"):
      return self.http_method_not_allowed(request, *args, **kwargs)
    if "next" in self.request.GET:
      return django.shortcuts.redirect('runexamples:valgrind', self.example.getNext().id)
    if "previous" in self.request.GET:
      return django.shortcuts.redirect('runexamples:valgrind', self.example.getPrevious().id)
    if "current" in self.request.GET:
      return django.shortcuts.redirect('runexamples:valgrind', self.example.getCurrent().id)
    return super().dispatch(request, *args, **kwargs)
  def get_context_data(self, **kwargs):
    context=super().get_context_data(**kwargs)
    context["navbar"]["buildsystem"]=True
    context["valgrind"]=self.valgrind
    return context

class DataTableValgrindError(base.views.DataTable):
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.errors=runexamples.models.Valgrind.objects.get(id=self.kwargs["id"]).errors

  # return the queryset to display [required]
  def queryset(self):
    return self.errors

  # return the field name in the dataset using for search/filter [required]
  def searchField(self):
    return "kind"

  @staticmethod
  def vertText(text, bold=False, size=16):
    escapedText=django.utils.html.escape(text)
    return django.utils.safestring.mark_safe('''<svg width="%d" height="%d">
      <text style="font-weight:%s;font-size:%dpx;font-family:sans-serif;text-anchor:middle;" x="-%d" y="%d" transform="rotate(-90)">%s</text>
    </svg>'''%(size, size*len(text), "bold" if bold else "normal", size, round(size*len(text)/2), round(0.8*size), escapedText))

  # return the "data", "sort key" and "class" for columns ["data":required; "sort key" and "class":optional]

  def colData_kind(self, ds):
    dropdown=django.utils.html.format_html(
   '''<span class="dropdown">
        <button class="btn btn-secondary btn-xs" type="button" data-toggle="dropdown">
          supp&nbsp;<i class="fa-solid fa-caret-down"></i>
        </button>
        <pre class="dropdown-menu" style="padding-left: 0.5em; padding-right: 0.5em;">{}</pre>
      </span><br/>''', ds.suppressionRawText)
    return base.helper.tooltip(
      django.utils.safestring.mark_safe(str(dropdown)+str(self.vertText(ds.kind, True, 24))),
      "runexamples/ValgrindError: id=%s"%(ds.id))
  def colSortKey_kind(self, ds):
    if ds.kind.startswith("Leak_") and ds.kind!="Leak_DefinitelyLost":
      return 1 # warning
    return 0 # error
  def colClass_kind(self, ds):
    return 'table-warning' if ds.kind.startswith("Leak_") and ds.kind!="Leak_DefinitelyLost" else "table-danger"

  def colData_detail(self, ds):
    ret=""
    for ws in ds.whatsAndStacks.order_by("nr"):
      ret+=django.utils.html.format_html('<h5 class="text-danger">{}</h5>', ws.what)
      ret+=django.utils.html.format_html('''
        <table id="{}" data-url="{}" class="table table-striped table-hover table-bordered table-sm w-100">
          <thead>
            <tr>
              <th>File:Line</th>
              <th>Function Name</th>
              <th>Library</th>
            </tr>
          </thead>
          <tbody>
          </tbody>
        </table>''', "valgrindStackTable_"+str(ws.id),
                           django.urls.reverse('runexamples:datatable_valgrindstack', args=[ws.id]))
    return ret
  def colSortKey_detail(self, ds):
    return ""

class DataTableValgrindStack(base.views.DataTable):
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.stacks=runexamples.models.ValgrindWhatAndStack.objects.get(id=self.kwargs["id"]).stacks

  def defaultOrderingColName(self):
    return "nr"

  # return the queryset to display [required]
  def queryset(self):
    return self.stacks.select_related("whatAndStack")

  # return the field name in the dataset using for search/filter [required]
  def searchField(self):
    return "file" # just a dummy

  # return the "data", "sort key" and "class" for columns ["data":required; "sort key" and "class":optional]

  def colData_fileLine(self, ds):
    path=""
    if ds.dir!="": path+=ds.dir+"/"
    if ds.file!="": path+=ds.file
    text=(path+":"+str(ds.line)) if ds.line is not None else path
    if text=="": text="-"
    repo=next(filter(lambda r: path.startswith("/mbsim-env/%s/"%(r)), ["fmatvec", "hdf5serie", "openmbv", "mbsim"]), None)
    if repo is not None:
      django.db.close_old_connections() # needed since the next line may create a new DB query
      buildRun=ds.whatAndStack.valgrindError.valgrind.example.run.build_run
      if buildRun is None:
        return base.helper.tooltip(text, "runexamples/ValgrindWhatAndStack: id=%d"%(ds.id))
      commitID=getattr(buildRun, repo+"UpdateCommitID")
      repoEle = buildRun.repos.get(repoName=repo)
      sourceURL=repoEle.sourcefilelineURL.format(sha=commitID,repofile=path[len("/mbsim-env/"+repo+"/"):],line=ds.line if ds.line is not None else 0)
      return base.helper.tooltip(django.utils.html.format_html('<a href="{}">{}</a>', sourceURL, text),
        "runexamples/ValgrindWhatAndStack: id=%d"%(ds.id))
    else:
      return base.helper.tooltip(text, "runexamples/ValgrindWhatAndStack: id=%d"%(ds.id))
  def colClass_fileLine(self, ds):
    return "text-break"

  def colData_function(self, ds):
    return django.utils.html.escape(ds.fn)
  def colClass_function(self, ds):
    return "text-break"

  def colData_library(self, ds):
    return django.utils.html.escape(ds.obj)
  def colClass_library(self, ds):
    return "text-break"

# xml output page
class XMLOutput(base.views.Base):
  template_name='runexamples/xmloutput.html'
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.example=runexamples.models.Example.objects.get(id=self.kwargs["id"])

  def dispatch(self, request, *args, **kwargs):
    if request.method not in ("GET", "HEAD"):
      return self.http_method_not_allowed(request, *args, **kwargs)
    if "next" in self.request.GET:
      return django.shortcuts.redirect('runexamples:xmloutput', self.example.getNext().id)
    if "previous" in self.request.GET:
      return django.shortcuts.redirect('runexamples:xmloutput', self.example.getPrevious().id)
    if "current" in self.request.GET:
      return django.shortcuts.redirect('runexamples:xmloutput', self.example.getCurrent().id)
    return super().dispatch(request, *args, **kwargs)

  def get_context_data(self, **kwargs):
    context=super().get_context_data(**kwargs)
    context["navbar"]["buildsystem"]=True
    context['example']=self.example
    return context

class DataTableXMLOutput(base.views.DataTable):
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.xmlOutputs=runexamples.models.Example.objects.get(id=self.kwargs["id"]).xmlOutputs

  # return the queryset to display [required]
  def queryset(self):
    return self.xmlOutputs

  # return the field name in the dataset using for search/filter [required]
  def searchField(self):
    return "filename"

  # return the "data", "sort key" and "class" for columns ["data":required; "sort key" and "class":optional]

  def colData_file(self, ds):
    return base.helper.tooltip(ds.filename, "runexamples/XMLOutput: id=%d"%(ds.id))
  def colSortKey_file(self, ds):
    return ds.filename
  def colClass_file(self, ds):
    return "text-break"

  def colData_result(self, ds):
    url=django.urls.reverse('base:textFieldFromDB', args=["runexamples", "XMLOutput", ds.id, "resultOutput"])
    if ds.resultOK:
      return '<span class="text-success"><i class="fa-solid fa-check"></i></span>&nbsp;<a href="%s">passed</a>'%(url)
    else:
      return '<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>&nbsp;<a href="%s">failed</a>'%(url)
  def colSortKey_result(self, ds):
    return ds.resultOK
  def colClass_result(self, ds):
    if ds.resultOK:
      return "table-success"
    else:
      return "table-danger"

# compare result output page
class CompareResult(base.views.Base):
  template_name='runexamples/compareresult.html'
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.example=runexamples.models.Example.objects.get(id=self.kwargs["id"])

  def dispatch(self, request, *args, **kwargs):
    if request.method not in ("GET", "HEAD"):
      return self.http_method_not_allowed(request, *args, **kwargs)
    if "next" in self.request.GET:
      return django.shortcuts.redirect('runexamples:compareresult', self.example.getNext().id)
    if "previous" in self.request.GET:
      return django.shortcuts.redirect('runexamples:compareresult', self.example.getPrevious().id)
    if "current" in self.request.GET:
      return django.shortcuts.redirect('runexamples:compareresult', self.example.getCurrent().id)
    return super().dispatch(request, *args, **kwargs)

  def get_context_data(self, **kwargs):
    context=super().get_context_data(**kwargs)
    context["navbar"]["buildsystem"]=True
    context['example']=self.example
    return context

class DataTableCompareResult(base.views.DataTable):
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.allResults=runexamples.models.CompareResult.objects.\
                      filter(compareResultFile__example__id=self.kwargs["id"]).select_related("compareResultFile")

  # return the queryset to display [required]
  def queryset(self):
    return self.allResults

  # return the field name in the dataset using for search/filter [required]
  def searchField(self):
    return "dataset"

  # return the "data", "sort key" and "class" for columns ["data":required; "sort key" and "class":optional]

  def colData_h5file(self, ds):
    return base.helper.tooltip(ds.compareResultFile.h5Filename, "runexamples/CompareResult: id=%d"%(ds.id))
  def colSortKey_h5file(self, ds):
    return ds.compareResultFile.h5Filename if ds.compareResultFile.h5Filename is not None else ""
  def colClass_h5file(self, ds):
    return "text-break"

  def colData_dataset(self, ds):
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINCUR:
      return '<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>&nbsp;[file not in cur]'
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINREF:
      return '<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>&nbsp;[file not in ref]'
    return django.utils.html.escape(ds.dataset)
  def colClass_dataset(self, ds):
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINCUR or ds.result==runexamples.models.CompareResult.Result.FILENOTINREF:
      return 'table-danger text-break'
    return 'text-break'

  def colData_label(self, ds):
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINCUR or ds.result==runexamples.models.CompareResult.Result.FILENOTINREF:
      return ''
    if ds.result==runexamples.models.CompareResult.Result.DATASETNOTINCUR:
      return '<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>&nbsp;[dataset not in cur]'
    if ds.result==runexamples.models.CompareResult.Result.DATASETNOTINREF:
      return '<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>&nbsp;[dataset not in ref]'
    return django.utils.html.escape(ds.label)
  def colClass_label(self, ds):
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINCUR or ds.result==runexamples.models.CompareResult.Result.FILENOTINREF:
      return 'text-break'
    if ds.result==runexamples.models.CompareResult.Result.DATASETNOTINCUR or ds.result==runexamples.models.CompareResult.Result.DATASETNOTINREF:
      return 'table-danger text-break'
    return 'text-break'

  def colData_result(self, ds):
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINCUR or ds.result==runexamples.models.CompareResult.Result.FILENOTINREF or \
       ds.result==runexamples.models.CompareResult.Result.DATASETNOTINCUR or ds.result==runexamples.models.CompareResult.Result.DATASETNOTINREF:
      return ''
    url=django.urls.reverse('runexamples:differenceplot', args=[ds.id])
    prefixDanger ='<span class="text-danger"><i class="fa-solid fa-circle-exclamation"></i></span>&nbsp;'
    prefixSuccess='<span class="text-success"><i class="fa-solid fa-circle-exclamation"></i></span>&nbsp;'
    if ds.result==runexamples.models.CompareResult.Result.LABELNOTINCUR:
      return prefixDanger+'<a href="%s">[label not in cur]</a>'%(url)
    if ds.result==runexamples.models.CompareResult.Result.LABELNOTINREF:
      return prefixDanger+'<a href="%s">[label not in ref]</a>'%(url)
    if ds.result==runexamples.models.CompareResult.Result.LABELDIFFER:
      return prefixDanger+'<a href="%s">[label differ]</a>'%(url)
    if ds.result==runexamples.models.CompareResult.Result.LABELMISSING:
      return prefixDanger+'<a href="%s">[label missing]</a>'%(url)
    if ds.result==runexamples.models.CompareResult.Result.PASSED:
      if ds.compareResultFile.h5File:
        return prefixSuccess+'<a href="%s">passed</a>'%(url)
      else:
        return prefixSuccess+'passed'
    return prefixDanger+'<a href="%s">failed</a>'%(url)
  def colSortKey_result(self, ds):
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINCUR:
      return -9e100
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINREF:
      return -8e100
    if ds.result==runexamples.models.CompareResult.Result.DATASETNOTINCUR:
      return -7e100
    if ds.result==runexamples.models.CompareResult.Result.DATASETNOTINREF:
      return -6e100
    if ds.result==runexamples.models.CompareResult.Result.LABELNOTINCUR:
      return -5e100
    if ds.result==runexamples.models.CompareResult.Result.LABELNOTINREF:
      return -4e100
    if ds.result==runexamples.models.CompareResult.Result.LABELDIFFER:
      return -3e100
    if ds.result==runexamples.models.CompareResult.Result.LABELMISSING:
      return -2e100
    if ds.result==runexamples.models.CompareResult.Result.FAILED:
      # ds.rtolminmax is 1e100 if the number of points differ
      return -ds.rtolminmax
    if ds.result==runexamples.models.CompareResult.Result.PASSED:
      return 1
    return 2
  def colClass_result(self, ds):
    if ds.result==runexamples.models.CompareResult.Result.FILENOTINCUR or ds.result==runexamples.models.CompareResult.Result.FILENOTINREF or \
       ds.result==runexamples.models.CompareResult.Result.DATASETNOTINCUR or ds.result==runexamples.models.CompareResult.Result.DATASETNOTINREF:
      return ''
    if ds.result==runexamples.models.CompareResult.Result.LABELNOTINCUR or ds.result==runexamples.models.CompareResult.Result.LABELNOTINREF or \
       ds.result==runexamples.models.CompareResult.Result.LABELDIFFER or ds.result==runexamples.models.CompareResult.Result.LABELMISSING:
      return 'table-danger'
    if ds.result==runexamples.models.CompareResult.Result.PASSED:
      return 'table-success'
    return 'table-danger'

# difference plot output page
class DifferencePlot(base.views.Base):
  template_name='runexamples/differenceplot.html'
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.compareResult=runexamples.models.CompareResult.objects.get(id=self.kwargs["id"])

  def dispatch(self, request, *args, **kwargs):
    if request.method not in ("GET", "HEAD"):
      return self.http_method_not_allowed(request, *args, **kwargs)
    if "next" in self.request.GET:
      return django.shortcuts.redirect('runexamples:differenceplot', self.compareResult.getNext().id)
    if "previous" in self.request.GET:
      return django.shortcuts.redirect('runexamples:differenceplot', self.compareResult.getPrevious().id)
    if "current" in self.request.GET:
      return django.shortcuts.redirect('runexamples:differenceplot', self.compareResult.getCurrent().id)
    return super().dispatch(request, *args, **kwargs)

  def get_context_data(self, **kwargs):
    context=super().get_context_data(**kwargs)
    context["navbar"]["buildsystem"]=True
    context['compareResult']=self.compareResult
    return context

# response to ajax requests -> output repository branches
@require_safe
def chartDifferencePlot(request, id):
  import h5py
  import tempfile
  import numpy

  def toUTF8(x):
    if type(x)==bytes:
      return x.decode("utf-8")
    if type(x)==list:
      return list(map(lambda e: toUTF8(e), x))
    return x

  ref=None
  cur=None
  absErr=None
  relErr=None
  isStr = False
  try:
    # get current result
    compareResult=runexamples.models.CompareResult.objects.filter(id=id).select_related("compareResultFile").get()
    with compareResult.compareResultFile.h5File.open("rb") as djangoF:
      try:
        tempF=tempfile.NamedTemporaryFile(mode='wb', delete=False)
        base.helper.copyFile(djangoF, tempF)
        tempF.close()
        h5F=h5py.File(tempF.name, "r")
        dataset=h5F[compareResult.dataset]
        timeCur=dataset[:,0].reshape((dataset.shape[0],1))
        try:
          colIdx=toUTF8(dataset.attrs["Column Label"].tolist()).index(toUTF8(compareResult.label))
          if h5py.check_string_dtype(dataset.dtype) is None:
            cur=dataset[:,colIdx]
          else:
            isStr = True
            cur=dataset.asstr()[:,colIdx]
        except ValueError:
          pass
      finally:
        os.unlink(tempF.name)

    # get reference result
    django.db.close_old_connections() # needed since the next line may create a new DB query
    exampleStatic=runexamples.models.ExampleStatic.objects.get(exampleName=compareResult.compareResultFile.example.exampleName)
    for r in exampleStatic.references.all():
      if r.h5FileName==compareResult.compareResultFile.h5FileName:
        break
    with r.h5File.open("rb") as djangoF:
      try:
        tempF=tempfile.NamedTemporaryFile(mode='wb', delete=False)
        base.helper.copyFile(djangoF, tempF)
        tempF.close()
        h5F=h5py.File(tempF.name, "r")
        dataset=h5F[compareResult.dataset]
        timeRef=dataset[:,0].reshape((dataset.shape[0],1))
        try:
          colIdx=toUTF8(dataset.attrs["Column Label"].tolist()).index(toUTF8(compareResult.label))
          if h5py.check_string_dtype(dataset.dtype) is None:
            ref=dataset[:,colIdx]
          else:
            isStr = True
            ref=dataset.asstr()[:,colIdx]
        except ValueError:
          pass
      finally:
        os.unlink(tempF.name)

    if not isStr:
      if cur is not None and ref is not None and ref.shape==cur.shape and \
         numpy.all(numpy.isclose(timeCur, timeRef, rtol=1e-12, atol=1e-12, equal_nan=True)):
        absErr=abs(ref-cur)
        relErr=absErr/(abs(ref)+1.0e-14) # avoid diff my zero
  finally:
    if not isStr:
      def np2Json(np):
        return list(map(lambda x: [x[0],0] if math.isnan(x[1]) else x, np.tolist()))
      return django.http.JsonResponse({
        "reference": None if ref is None else np2Json(numpy.concatenate((timeRef,ref.reshape((dataset.shape[0],1))), axis=1)),
        "current": None if cur is None else np2Json(numpy.concatenate((timeCur,cur.reshape((timeCur.shape[0],1))), axis=1)),
        "abs": None if absErr is None else np2Json(numpy.concatenate((timeCur,absErr.reshape((dataset.shape[0],1))), axis=1)),
        "rel": None if relErr is None else np2Json(numpy.concatenate((timeCur,relErr.reshape((dataset.shape[0],1))), axis=1)),
      })
    else:
      # for strings just return the data
      return django.http.JsonResponse({
        "referenceStr": ref.tolist(),
        "currentStr": cur.tolist(),
      })

@require_safe
def allExampleStatic(request):
  allEx={}
  for ex in runexamples.models.ExampleStatic.objects.all():
    references=[]
    for ref in ex.references.all():
      references.append({"id": ref.id, "h5FileName": ref.h5FileName, "h5FileSHA1": ref.h5FileSHA1})
    allEx[ex.exampleName]={
      "refTime": ex.refTime.total_seconds() if ex.refTime is not None else None,
      "references": references,
    }
  return django.http.JsonResponse(allEx, json_dumps_params={"indent": 2})



def readLCov(f, stopAfterFile=None):
  lcovdata=[]
  readNextFile=True
  for lcovLine_ in f:
    lcovLine = lcovLine_.decode("utf-8")
    if lcovLine.startswith("SF:"):
      if not readNextFile:
        return lcovdata
      linecoverage=[]
      lcovdatafile={readLCov.LINECOVERAGE: linecoverage}
      absfile=lcovLine[3:].rstrip()
      lcovdata.append((absfile, lcovdatafile))
      if absfile==stopAfterFile:
        readNextFile=False
    if lcovLine.startswith("DA:"):
      lineNr_count=lcovLine[3:].rstrip().split(",")
      linecoverage.append((int(lineNr_count[0]), int(lineNr_count[1])))
  return lcovdata
readLCov.LINECOVERAGE=0

def inlineProgressBar(rate, color, width=200, height=20):
  boarderwidth=1
  boardercolor="#DDDDDD"
  bgcolor="#EEEEEE"
  return django.utils.safestring.mark_safe(f'''
    <svg width="{width}" height="{height}" viewBox="0 0 {width} {height}">
      <rect style="fill: {bgcolor}; stroke: {boardercolor}; stroke-width: {boarderwidth};"
            width="{width-boarderwidth}" height="{height-boarderwidth}" x="{boarderwidth/2}" y="{boarderwidth/2}"/>
      <rect style="fill: {color};"
            width="{(width-2*boarderwidth)*rate}" height="{height-2*boarderwidth}" x="{boarderwidth}" y="{boarderwidth}"/>
    </svg>''')

# per directory and file coverage
class DirFileCoverage(base.views.Base):
  template_name='runexamples/dirfilecoverage.html'
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.run=runexamples.models.Run.objects.get(id=self.kwargs["id"])
  def get_context_data(self, **kwargs):
    context=super().get_context_data(**kwargs)
    context['run']=self.run
    context['htmltree']=self.prepareCoverageData()
    return context
  def prepareCoverageData(self):
    # read lcov file and save in lcovdata dict
    with self.run.coverageFile.open("rb") as f:
      lcovdata=readLCov(f)

    prefixIdx=len(self.run.sourceDir.split("/"))

    # create per hierarchical dir/file line coverage from lcovdata and save to treeroot
    CHILDREN=0
    TOTALLINES=1
    ABSFILE=2
    COVEREDLINES=3
    
    treeroot={TOTALLINES: 0, COVEREDLINES: 0, ABSFILE: "ROOT", CHILDREN: {}}
    for absfile, lcovdatafile in lcovdata:
      treenode=treeroot
      treepath=[treenode]
      for filenamepart in absfile.split("/"):
        treenode_children=treenode[CHILDREN]
        treenode=treenode_children.setdefault(filenamepart, {TOTALLINES: 0, COVEREDLINES: 0,
                                                             ABSFILE: urllib.parse.quote(absfile,safe=""), CHILDREN: {}})
        treepath.append(treenode)
      lcovdatafile_linecoverage=lcovdatafile[readLCov.LINECOVERAGE]
      totalLines=len(lcovdatafile_linecoverage)
      coveredLines=sum(1 for _ in filter(lambda linecoverage_item: linecoverage_item[1]>0, lcovdatafile_linecoverage))
      treepathlast=treepath[-1]
      treepathlast[TOTALLINES]=totalLines
      treepathlast[COVEREDLINES]=coveredLines
      for filenamepart in reversed(treepath[:-1]):
        filenamepart[TOTALLINES]+=totalLines
        filenamepart[COVEREDLINES]+=coveredLines
    
    # convert treeroot to html content
    def convertToHTMLTree(treenode, collapseAtIndent, htmltree, indent=0):
      treenode_children=treenode[CHILDREN]
      for filenamepart, treenode_children_p in sorted(treenode_children.items(),
          key=lambda x: ("1" if len(x[1][CHILDREN])!=0 else "2")+"|"+x[0]): # loop through sorted first by dir/file and alphanumerical
        totalLines=treenode_children_p[TOTALLINES]
        coveredLines=treenode_children_p[COVEREDLINES]
        rate=1 if totalLines==0 else coveredLines/totalLines
        color=base.helper.lcovColor(rate)
        if len(treenode_children_p[CHILDREN])==0:
          icon='<i class="fa-solid fa-file" style="font-size: 16px"></i>'
          href=django.urls.reverse('runexamples:filecoverage', args=[self.run.id, prefixIdx, treenode_children_p[ABSFILE]])
        else:
          icon='<i class="fa-solid fa-folder" style="font-size: 16px"></i>'
          href=None
        if indent-prefixIdx+1>=0:
          htmltree.append({
            "indent": indent-prefixIdx+1,
            "collapsed": indent>=collapseAtIndent,
            "hiddencount": max(0, indent-collapseAtIndent),
            "icon": icon,
            "name": f'{filenamepart}' if indent-prefixIdx+1>0 else f'<All Repositories>',
            "href": href,
            "color": color,
            "rate": rate*100,
            "rateprogress": inlineProgressBar(rate, color, 200, 15),
            "totallines": totalLines,
            "uncoveredlines": totalLines-coveredLines,
          })
        convertToHTMLTree(treenode_children_p, collapseAtIndent, htmltree, indent+1)
    htmltree=[]
    convertToHTMLTree(treeroot, prefixIdx, htmltree, 0)
    return htmltree

# per file coverage
class FileCoverage(base.views.Base):
  template_name='runexamples/filecoverage.html'
  def setup(self, request, *args, **kwargs):
    super().setup(request, *args, **kwargs)
    self.run=runexamples.models.Run.objects.get(id=self.kwargs["id"])
    self.absfile=urllib.parse.unquote(self.kwargs["absfile"])
    self.prefixIdx=self.kwargs["prefixIdx"]
  def get_context_data(self, **kwargs):
    context=super().get_context_data(**kwargs)
    context['run']=self.run

    # get line coverage
    with self.run.coverageFile.open("rb") as f:
      lcovdata=readLCov(f, stopAfterFile=self.absfile)
    linecoverage=lcovdata[-1][1][readLCov.LINECOVERAGE]

    totalLines=len(linecoverage)
    coveredLines=sum(1 for _ in filter(lambda linecoverage_item: linecoverage_item[1]>0, linecoverage))
    rate=1 if totalLines==0 else coveredLines/totalLines
    context['rate']=rate*100
    color=base.helper.lcovColor(rate)
    context['color']=color
    context['rateprogress']=inlineProgressBar(rate, color, 200, 18)

    # get source file
    repoLocal=self.absfile.split("/")[self.prefixIdx]
    repofile="/".join(self.absfile.split("/")[self.prefixIdx+1:])
    context['absfile']=repoLocal+"/"+repofile
    tool = self.run.build_run.repos.get(repoName=repoLocal)
    sha=tool.updateCommitID
    sourcefile=tool.sourcefileURL.format(sha=sha, repofile=repofile)
    context['filesource']=sourcefile
    response=requests.get(sourcefile)
    if response.status_code!=200:
      context["htmltree"]=[{
        "linenr": 1,
        "callcount": -1,
        "line": "Cannot get raw file content.",
      }]
      return context
    filecontent=response.content

    htmltree=[]
    linecovIter = iter(linecoverage)
    covLine=(0,0)
    sourceLineNr=0
    for line in filecontent.splitlines():
      sourceLineNr+=1
      while covLine[0]<sourceLineNr:
        covLine=next(linecovIter, (1e9,0))
      line=line.decode("utf-8")
      htmltree.append({
        "linenr": sourceLineNr,
        "callcount": covLine[1] if covLine[0]==sourceLineNr else -1,
        "line": line,
      })
    context["htmltree"]=htmltree
    return context
