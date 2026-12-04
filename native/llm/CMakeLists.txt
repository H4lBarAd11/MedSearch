# MedSearch — the built-in model as one library: llama.cpp and medsearch_llm.cpp.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
# native/llm/build.sh runs it, with LLAMA_SRC the pinned llama.cpp.
cmake_minimum_required(VERSION 3.21)
project(MedSearchLLM CXX C)

set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_APP OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_UI OFF CACHE BOOL "" FORCE)
set(LLAMA_OPENSSL OFF CACHE BOOL "" FORCE)
set(LLAMA_CONNECT OFF CACHE BOOL "" FORCE)
set(LLAMA_SUBPROCESS OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
set(GGML_METAL ON CACHE BOOL "" FORCE)
set(GGML_METAL_EMBED_LIBRARY ON CACHE BOOL "" FORCE)
add_subdirectory(${LLAMA_SRC} llama EXCLUDE_FROM_ALL)

add_library(medsearch_llm SHARED medsearch_llm.cpp)
target_link_libraries(medsearch_llm PRIVATE llama)
set_target_properties(medsearch_llm PROPERTIES CXX_STANDARD 17)
