"""Incremental resync of GitLab files, folders, skills and plugins.

``diff.py`` computes what changed in a repository since the cursor (``changed_paths_since``).
``files.py``, ``folders.py``, ``skills.py`` and ``plugins.py`` hold one kind each. All of
them are plain functions that take the ``GitLabClient``, like ``resync_skills`` in
``helpers/skill_plugin_resync.py`` does for the full sync.
"""
