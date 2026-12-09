// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
#import "PythonEngine.h"
#include <Python/Python.h>
#include <signal.h>

static BOOL failed(PyStatus status, NSString **error) {
    if (!PyStatus_Exception(status)) return NO;
    *error = @(status.err_msg ?: "Python could not start.");
    return YES;
}

static NSString *pythonError(void) {
    PyObject *raised = PyErr_GetRaisedException();
    PyObject *text = raised ? PyObject_Repr(raised) : NULL;
    const char *utf8 = text ? PyUnicode_AsUTF8(text) : NULL;
    NSString *out = utf8 ? @(utf8) : @"Python stopped without saying why.";
    Py_XDECREF(text);
    Py_XDECREF(raised);
    return out;
}

static NSString *call(NSString *dataDir, NSString **error) {
    PyObject *module = PyImport_ImportModule("native_engine");
    PyObject *value = !module ? NULL
        // The app's own data has no folder of its own: "", which fileSystemRepresentation refuses.
        : dataDir ? PyObject_CallMethod(module, "start", "s", dataDir.length ? dataDir.fileSystemRepresentation : "")
        : PyObject_CallMethod(module, "serve", NULL);
    const char *utf8 = value ? PyUnicode_AsUTF8(value) : NULL;
    NSString *answer = utf8 ? @(utf8) : nil;
    if (!utf8) *error = pythonError();
    Py_XDECREF(value);
    Py_XDECREF(module);
    return answer;
}

static BOOL startPython(NSString *home, NSArray<NSString *> *paths, BOOL handlers, NSString **error) {
    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    if (failed(Py_PreInitialize(&pre), error)) return NO;

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.write_bytecode = 0;             // the app bundle is signed
    // A terminal's Ctrl-C needs them; the window's app must not have them.
    config.install_signal_handlers = handlers;
    // Python ignores SIGPIPE only with its handlers: without, a closed connection ends the app.
    if (!handlers) signal(SIGPIPE, SIG_IGN);
    config.module_search_paths_set = 1;
    BOOL bad = failed(PyConfig_SetBytesString(&config, &config.home, home.fileSystemRepresentation), error);
    for (NSString *path in paths) {
        if (bad) break;
        wchar_t *wide = Py_DecodeLocale(path.fileSystemRepresentation, NULL);
        bad = failed(PyWideStringList_Append(&config.module_search_paths, wide), error);
        PyMem_RawFree(wide);
    }
    if (!bad) bad = failed(Py_InitializeFromConfig(&config), error);
    PyConfig_Clear(&config);
    return !bad;
}

NSString *MSStartEngine(NSString *home, NSArray<NSString *> *paths, NSString *dataDir, NSString **error) {
    if (!startPython(home, paths, NO, error)) return nil;
    NSString *answer = call(dataDir, error);
    PyEval_SaveThread();                   // the server's threads need the lock
    return answer;
}

NSString *MSServeAgain(NSString **error) {
    PyGILState_STATE lock = PyGILState_Ensure();
    NSString *answer = call(nil, error);
    PyGILState_Release(lock);
    return answer;
}

int MSRunCommandLine(NSString *home, NSArray<NSString *> *paths, NSString *dataDir, NSArray<NSString *> *args) {
    NSString *error = nil;
    if (!startPython(home, paths, YES, &error)) {
        fprintf(stderr, "MedSearch: %s\n", error.UTF8String);
        return 1;
    }
    PyObject *list = PyList_New(0);
    for (NSString *arg in args) {
        // Not fileSystemRepresentation: it decomposes accents, so "Università" stops matching.
        PyObject *item = PyUnicode_FromString(arg.UTF8String);
        if (item) PyList_Append(list, item);
        Py_XDECREF(item);
    }
    PyObject *module = PyImport_ImportModule("native_engine");
    PyObject *value = module ? PyObject_CallMethod(module, "command_line", "sO",
                                                   dataDir.length ? dataDir.fileSystemRepresentation : "", list) : NULL;
    int code = value && PyLong_Check(value) ? (int)PyLong_AsLong(value) : 1;
    if (!value) PyErr_Print();
    Py_XDECREF(value);
    Py_XDECREF(module);
    Py_XDECREF(list);
    return code;
}
