"""Async-validation mixins for FormworkForm and FormworkModelForm.

Adds ``ais_valid()``, ``afull_clean()``, and ``asave()`` so async
``clean_<field>()`` and ``clean()`` methods can use the async ORM without
``sync_to_async`` wrappers.  Use ``FormworkForm`` or ``FormworkModelForm``
directly; they compose these mixins automatically.
"""

from __future__ import annotations

import inspect
from functools import partial
from typing import TYPE_CHECKING, Any, NoReturn

from asgiref.sync import sync_to_async
from django.core.exceptions import ValidationError

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.db import models

__all__ = [
    "AsyncFormMixin",
    "AsyncModelFormMixin",
]


def _force_async_enabled() -> bool:
    from django.conf import settings

    return getattr(settings, "FORMWORK_FORCE_ASYNC", False)


async def run_method(method: Callable[[], Any]) -> Any:  # noqa: ANN401
    """Await an async method, and run a sync one, which can use the ORM, in a worker thread."""
    if inspect.iscoroutinefunction(method):
        return await method()
    return await sync_to_async(method)()


def _check_force_async(form: object, sync_name: str, async_name: str) -> None:
    # Formsets and FormworkRowSaveMixin have no async API, so their forms keep the sync one.
    # So does the form's own save(), which asave() runs in a worker thread.
    exempt = getattr(form, "_formwork_in_table", False) or getattr(form, "_in_asave", False)
    if _force_async_enabled() and not exempt:
        msg = f"FORMWORK_FORCE_ASYNC is enabled. Use {async_name}() instead of {sync_name}()."
        raise RuntimeError(msg)


def _check_sync_validation(form: Any) -> None:  # noqa: ANN401
    """Raise when a check of ``form`` is async, as the sync validation would drop its coroutine unawaited."""
    for name in (*(f"clean_{field}" for field in form.fields), "clean", "validate_unique", "validate_constraints"):
        if inspect.iscoroutinefunction(getattr(form, name, None)):
            msg = f"{type(form).__name__}.{name}() is async. Use ais_valid(), or make it sync for a formset."
            raise RuntimeError(msg)


class AsyncFormMixin:
    """Adds async validation to FormworkForm.

    Detects whether ``clean_<field>()`` and ``clean()`` are sync or async
    via ``inspect.iscoroutinefunction()`` and calls them accordingly.
    """

    def full_clean(self: Any) -> None:
        # A template reads form.errors of an unbound form too, which has nothing to validate.
        if self.is_bound:
            _check_force_async(self, "full_clean", "afull_clean")
            _check_sync_validation(self)
        super().full_clean()  # type: ignore[misc]

    def is_valid(self: Any) -> bool:
        _check_force_async(self, "is_valid", "ais_valid")
        return super().is_valid()  # type: ignore[misc]

    async def ais_valid(self: Any) -> bool:
        """``is_valid()`` that awaits an async ``clean_<name>()`` or ``clean()``."""
        if not self.is_bound:
            return False
        if self._errors is None:
            await self.afull_clean()
        return not self._errors

    async def afull_clean(self: Any) -> None:
        """``full_clean()`` with every ORM-capable step run in a worker thread or awaited."""
        from django.forms.utils import ErrorDict

        self._errors = ErrorDict(renderer=self.renderer)
        if not self.is_bound:
            return
        self.cleaned_data: dict[str, Any] = {}
        if self.empty_permitted and not self.has_changed():
            return

        await self._aclean_fields()
        await self._aclean_form()
        await self._apost_clean()

    async def _aclean_fields(self: Any) -> None:
        for name, bf in self._bound_items():
            field = bf.field
            try:
                # A field's clean() may hit the ORM (e.g. ModelChoiceField
                # resolving a FK), so run it off the event loop.
                self.cleaned_data[name] = await sync_to_async(field._clean_bound_field)(bf)  # noqa: SLF001
                method = getattr(self, f"clean_{name}", None)
                if method is not None:
                    self.cleaned_data[name] = await run_method(method)
            except ValidationError as e:
                self.add_error(name, e)

    async def _aclean_form(self: Any) -> None:
        try:
            cleaned_data = await run_method(self.clean)
        except ValidationError as e:
            self.add_error(None, e)
        else:
            if cleaned_data is not None:
                self.cleaned_data = cleaned_data

    async def _apost_clean(self: Any) -> None:
        """Hook for subclasses. No-op on base forms."""


class AsyncModelFormMixin(AsyncFormMixin):
    """Extends :class:`AsyncFormMixin` with async model operations.

    Adds ``asave()``, async unique/constraint validation, and async
    M2M saving.
    """

    def save(self: Any, commit: bool = True) -> Any:  # noqa: FBT001, FBT002, ANN401
        _check_force_async(self, "save", "asave")
        return super().save(commit=commit)  # type: ignore[misc]

    # The async _post_clean (model construction and validation) is
    # _DirtyOnlyModelFormMixin._apost_clean in django_formwork.forms, which
    # precedes this mixin in the MRO of both model form base classes.

    async def avalidate_unique(self: Any) -> None:
        """Run the form's ``validate_unique()``."""
        await run_method(self.validate_unique)

    async def avalidate_constraints(self: Any) -> None:
        """Run the form's ``validate_constraints()``."""
        await run_method(self.validate_constraints)

    async def asave(self: Any, commit: bool = True) -> models.Model:  # noqa: FBT001, FBT002
        """``save()`` for async code; after ``commit=False``, await ``asave_m2m()``.

        Runs a ``save()`` that the form overrides, unless the form overrides ``asave()`` too.
        """
        if self._errors is None:
            await self.afull_clean()
        if self._errors:
            raise ValueError(
                "The {} could not be {} because the data didn't validate.".format(
                    self.instance._meta.object_name,  # noqa: SLF001
                    "created" if self.instance._state.adding else "changed",  # noqa: SLF001
                ),
            )
        cls = type(self)
        if cls.save is not AsyncModelFormMixin.save and cls.asave is AsyncModelFormMixin.asave:
            self._in_asave = True
            try:
                instance = await run_method(partial(self.save, commit=commit))
            finally:
                self._in_asave = False
        else:
            instance = self.instance
            if commit:
                await instance.asave()
                await sync_to_async(self._save_m2m)()
            else:
                self.save_m2m = self._save_m2m
        if not commit:
            # save() can put its own hook in place of Django's.
            self.asave_m2m = partial(run_method, vars(self).get("save_m2m", self._save_m2m))
            self.save_m2m = self._reject_sync_save_m2m
        return instance

    asave.alters_data = True  # type: ignore[attr-defined]

    def _reject_sync_save_m2m(self: Any) -> NoReturn:
        """Raise on the sync ``save_m2m`` hook after ``asave(commit=False)``."""
        msg = "This form was saved with asave(commit=False). Await form.asave_m2m() instead of calling save_m2m()."
        raise RuntimeError(msg)
