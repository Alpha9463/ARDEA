"""Adapters — concrete implementations of the ports.

Heavy third-party libraries are imported lazily inside each adapter so that
``import ardea`` and the offline test/slice path never require optional extras.
"""
