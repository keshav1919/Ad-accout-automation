"""Automation core package for Meta Business Suite Ad Account creation."""
from .states import AutomationState
from .engine import automation_engine, AutomationEngine

__all__ = ["AutomationState", "automation_engine", "AutomationEngine"]
