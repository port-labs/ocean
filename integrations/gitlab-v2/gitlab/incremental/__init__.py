"""Incremental resync of GitLab files, folders, skills and plugins.

Layout:

* ``diff.py`` - ``changed_paths_since``, the repository diff. It is a ``GitLabClient``
  method because it calls the API and is cached per client.
* ``files.py``, ``folders.py``, ``skills.py``, ``plugins.py`` - one module per kind. Each
  is a plain function that takes the client and uses the diff, like ``resync_skills`` in
  ``helpers/skill_plugin_resync.py`` does for the full sync.
"""
