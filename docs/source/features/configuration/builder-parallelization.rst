Builder Parallelization
=======================

.. list-table::
   :header-rows: 0

   * - **Applies To:**
     - :bdg-success:`Pipeline Bundle`
   * - **Configuration Scope:**
     - :bdg-success:`Global` :bdg-success:`Pipeline Configuration`
   * - **Databricks Docs:**
     - NA

Overview
--------
The Lakeflow Framework supports parallel processing using ``ThreadPoolExecutor`` in two distinct phases:

1. **Data flow specification building (enabled by default).** Reading spec files, expanding template ``parameter_sets``, validating schemas, and applying version mappings run in parallel across worker threads sized by ``override_max_workers`` (or ``cores - 1``). This is particularly beneficial for large pipelines with many data flow specifications or complex specifications requiring validation and transformation.
2. **Pipeline initialization (disabled by default, experimental).** By default, ``DataFlow`` objects are built and registered sequentially on the main thread. Setting ``pipeline_builder_disable_threading`` to ``false`` enables parallel ``DataFlow`` construction while keeping SDP table, view, and flow registration sequential on the main thread.

.. warning::

   Pipeline initialization threading (``pipeline_builder_disable_threading: false``) is **experimental** and stability may be an issue. Leave it disabled (the default) unless you are testing or troubleshooting parallel initialization.

The framework automatically detects the number of logical CPU cores available on the Spark driver using ``os.cpu_count()`` and sets the default max workers to ``cores - 1`` to reserve one core for system operations. This ensures optimal performance while maintaining system stability. If CPU core detection fails, the framework falls back to a default of 1 worker thread.

Parameters
----------

.. list-table::
   :header-rows: 1
   :widths: auto

   * - **Parameter**
     - **Type**
     - **Default Value**
     - **Phase**
     - **Description**
   * - ``override_max_workers``
     - Integer
     - NA
     - Spec Building / Pipeline Initialization
     - Should only be used if the auto-detected default is not working. Controls the maximum number of worker threads used during data flow specification building (enabled by default):

       - Reading data flow specification files from the file system
       - Expanding template ``parameter_sets`` into concrete specs (template definition is loaded once on the main thread)
       - Validating data flow specifications against schemas
       - Applying data flow specification version mappings and transformations

       When ``pipeline_builder_disable_threading`` is explicitly set to ``false``, ``override_max_workers`` also sizes the thread pool used for building ``DataFlow`` objects (no SDP calls). SDP table, view, and flow registration always runs sequentially on the main thread, in spec order.
   * - ``pipeline_builder_disable_threading``
     - Boolean
     - True
     - Pipeline Initialization
     - Controls threading during pipeline initialization only (does not affect data flow specification building). When omitted or ``true`` (the default), ``DataFlow`` objects are built and registered sequentially on the main thread. When ``false`` (**experimental**, stability may be an issue), ``DataFlow`` objects are built in parallel using a thread pool sized by ``override_max_workers`` (or ``cpu_count() - 1``), while SDP registration still runs sequentially on the main thread.

Configuration
-------------

Global Configuration
~~~~~~~~~~~~~~~~~~~~~
Configure these parameters globally for all pipelines in your ``src/lakeflow_framework/config/default/global.json|yaml`` file:

.. tabs::

   .. tab:: JSON

      .. code-block:: json
         :linenos:
         :emphasize-lines: 7

         {
             "spark_config": {
                 "spark.databricks.sql.streamingTable.cdf.applyChanges.returnPhysicalCdf": true,
                 "pipelines.streamingFlowReadOptionsEnabled": true,
                 "pipelines.externalSink.enabled": true
             },
             "override_max_workers": 4,
             "mandatory_table_properties": {
                 "delta.logRetentionDuration": "interval 45 days",
                 "delta.deletedFileRetentionDuration": "interval 45 days",
                 "delta.enableRowTracking": "true"
             }
         }

   .. tab:: YAML

      .. code-block:: yaml
         :linenos:
         :emphasize-lines: 5

         spark_config:
           spark.databricks.sql.streamingTable.cdf.applyChanges.returnPhysicalCdf: true
           pipelines.streamingFlowReadOptionsEnabled: true
           pipelines.externalSink.enabled: true
         override_max_workers: 4
         mandatory_table_properties:
           delta.logRetentionDuration: interval 45 days
           delta.deletedFileRetentionDuration: interval 45 days
           delta.enableRowTracking: 'true'

Troubleshooting
---------------

**Debugging Core Detection:**

The framework logs the detected core count and calculated default max workers during initialization:

.. code-block:: text

    INFO - Logical cores (threads): 4
    INFO - Default max workers: 3
