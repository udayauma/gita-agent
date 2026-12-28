"""Retrieval: for a lesson's verses, find what the teacher says about them.

Order of preference (docs/content_spec.md section 4.5, docs/mvp_spec.md section 6.2):

1. passages in which he recites or names one of the verses;
2. otherwise the passage closest in meaning, if it is close enough;
3. otherwise nothing, and the lesson goes out canon-only and says so (M-7).

Everything is held in memory. A few hundred passages are a dictionary lookup and one
matrix multiplication; there is no vector database.
"""
