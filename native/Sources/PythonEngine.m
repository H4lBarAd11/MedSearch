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

NSString *MSStartEngine(NSString *home, NSArray<NSString *> *paths, NSString *dataDir, NSString **error) {
    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    if (failed(Py_PreInitialize(&pre), error)) return nil;

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.write_bytecode = 0;             // the app bundle is signed
    config.install_signal_handlers = 0;
    // Python ignores SIGPIPE only with its handlers: without, a closed connection ends the app.
    signal(SIGPIPE, SIG_IGN);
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
    if (bad) return nil;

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
