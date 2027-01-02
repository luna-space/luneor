# `luneor.attitude`

This module calculates the attitude of the spacecraft during a transfer. [The attitude](../guide/design.md#the-attitude)
in the guide explains the section `attitude` of a case.

```{eval-rst}
.. automodule:: luneor.attitude
   :no-index:
```

## The section of the case

```{eval-rst}
.. autoclass:: luneor.attitude.Attitude
   :members:
```

## The profile and the joint solve

```{eval-rst}
.. autoclass:: luneor.attitude.Profile
   :members:

.. autoclass:: luneor.attitude.PointAttitude
   :members:

.. autoclass:: luneor.attitude.PointSolve
   :members:

.. autoclass:: luneor.attitude.Demand
   :members:

.. autofunction:: luneor.attitude.profile

.. autofunction:: luneor.attitude.joint
```
