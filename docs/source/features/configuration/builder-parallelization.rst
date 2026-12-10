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
The Lakeflow Framework supports parallel processing during both data flow specification building and pipeline initialization phases to improve performance and reduce initialization time. 
This feature utilizes ThreadPoolExecutor to process multiple operations concurrently, which is particularly beneficial for:

- Large pipelines with many data flow specifications
- Complex data flow specifications requiring validation and transformation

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
     - Pipeline Initialization
     - Should only be used if the auto-detected default is not working. Controls the maximum number of worker threads used when:

       - Reading data flow specification files from the file system
       - Expanding template ``parameter_sets`` into concrete specs (template definition is loaded once on the main thread)
       - Validating data flow specifications against schemas
       - Applying data flow specification version mappings and transformations
       - Building DataFlow objects from data flow specifications (no SDP calls)

       SDP table, view, and flow registration always runs sequentially on the main thread, in spec order.
   * - ``pipeline_builder_disable_threading``
     - Boolean
     - False
     - Pipeline Initialization
     - When ``true``, builds and registers each DataFlow sequentially. When omitted or ``false``
       (the default), DataFlow objects are built in parallel using a thread pool sized by
       ``override_max_workers`` (or ``cpu_count() - 1``). Registration still runs sequentially.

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
