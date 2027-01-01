# `luneor.design`

[Designing a transfer](../guide/design.md) in the guide shows these at work.

```{eval-rst}
.. automodule:: luneor.design
   :no-index:
```

## The case

```{eval-rst}
.. autoclass:: luneor.design.Case
   :members:

.. autoclass:: luneor.design.Orbit
   :members:

.. autoclass:: luneor.design.Target
   :members:

.. autoclass:: luneor.design.Range
   :members:

.. autoclass:: luneor.design.Spacecraft
   :members:

.. autoclass:: luneor.design.Operations
   :members:

.. autoclass:: luneor.design.Objective
   :members:

.. autoclass:: luneor.design.Forces
   :members:

.. autoclass:: luneor.design.Drag
   :members:

.. autoclass:: luneor.design.PathConstraints
   :members:

.. autoclass:: luneor.design.Settings
   :members:

.. autoclass:: luneor.design.Flight
   :members:

.. autoclass:: luneor.design.Resolve
   :members:

.. autofunction:: luneor.design.read_case

.. autofunction:: luneor.design.case_of
```

## The solve

```{eval-rst}
.. autoclass:: luneor.design.Transfer
   :members:

.. autoclass:: luneor.design.History
   :members:

.. autoclass:: luneor.design.Law
   :members:

.. autoclass:: luneor.design.ThrustProfile
   :members:

.. autoclass:: luneor.design.Accuracy
   :members:

.. autoexception:: luneor.design.DesignError

.. autofunction:: luneor.design.solve

.. autofunction:: luneor.design.fastest
```

## The solver's log and diagnosis

```{eval-rst}
.. autoclass:: luneor.design.Log
   :members:

.. autoclass:: luneor.design.Solve
   :members:

.. autoclass:: luneor.design.Iteration
   :members:

.. autoclass:: luneor.design.Diagnosis
   :members:
```

## Estimates before the solve

```{eval-rst}
.. autofunction:: luneor.design.expected_duration_days

.. autofunction:: luneor.design.expected_delta_v_m_s

.. autofunction:: luneor.design.light_share

.. autofunction:: luneor.design.switch_on_eccentricity
```
