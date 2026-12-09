Contributors
============

Guides for contributing to the Lakeflow Framework — environment setup, workflow, git conventions, import rules, and documentation.

Browse the guides below. For community integrations, see :doc:`/contributors/contrib` in the sidebar.

Contribution standards, code style, test requirements, and the AI-assisted contribution rules are in `AGENTS.md <https://github.com/databricks-solutions/lakeflow_framework/blob/main/AGENTS.md>`_ at the repository root. They apply to human and agent contributors alike.

.. raw:: html

   <div class="lf-feature-grid lf-hub-grid">
     <article class="lf-feature-card">
       <div class="lf-feature-card__header">
         <h3 class="lf-feature-card__title">Set up your environment</h3>
       </div>
       <hr class="lf-feature-card__divider" />
       <p class="lf-feature-card__body">Clone the repo, install dev dependencies from lockfiles, and configure VS Code for framework development.</p>
       <a class="lf-feature-card__link" href="dev-env.html">
         <svg class="lf-feature-card__link-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M4 11v2h12l-5.5 5.5 1.42 1.42L20.84 12l-8.92-8.92L10.5 4.5 16 10H4z"/></svg>
         Open guide
       </a>
     </article>
     <article class="lf-feature-card">
       <div class="lf-feature-card__header">
         <h3 class="lf-feature-card__title">Branching, versioning &amp; releases</h3>
       </div>
       <hr class="lf-feature-card__divider" />
       <p class="lf-feature-card__body">Trunk-based git, branch naming, manual VERSION bumps, and release conventions — read before opening a pull request.</p>
       <a class="lf-feature-card__link" href="dev-git.html">
         <svg class="lf-feature-card__link-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M4 11v2h12l-5.5 5.5 1.42 1.42L20.84 12l-8.92-8.92L10.5 4.5 16 10H4z"/></svg>
         Open guide
       </a>
     </article>
     <article class="lf-feature-card">
       <div class="lf-feature-card__header">
         <h3 class="lf-feature-card__title">Contribution workflow</h3>
       </div>
       <hr class="lf-feature-card__divider" />
       <p class="lf-feature-card__body">Issue, branch, test, document, pull request, and post-merge verification.</p>
       <a class="lf-feature-card__link" href="dev-steps.html">
         <svg class="lf-feature-card__link-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M4 11v2h12l-5.5 5.5 1.42 1.42L20.84 12l-8.92-8.92L10.5 4.5 16 10H4z"/></svg>
         Open guide
       </a>
     </article>
     <article class="lf-feature-card">
       <div class="lf-feature-card__header">
         <h3 class="lf-feature-card__title">Import conventions</h3>
       </div>
       <hr class="lf-feature-card__divider" />
       <p class="lf-feature-card__body"><code>lakeflow_framework.*</code> canonical imports, compat shims, and rules for tests, scripts, and samples.</p>
       <a class="lf-feature-card__link" href="imports.html">
         <svg class="lf-feature-card__link-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M4 11v2h12l-5.5 5.5 1.42 1.42L20.84 12l-8.92-8.92L10.5 4.5 16 10H4z"/></svg>
         Open guide
       </a>
     </article>
     <article class="lf-feature-card">
       <div class="lf-feature-card__header">
         <h3 class="lf-feature-card__title">Write &amp; build docs</h3>
       </div>
       <hr class="lf-feature-card__divider" />
       <p class="lf-feature-card__body">reStructuredText source, Sphinx build, lockfiles, styling, and adding feature documentation.</p>
       <a class="lf-feature-card__link" href="dev-docs.html">
         <svg class="lf-feature-card__link-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M4 11v2h12l-5.5 5.5 1.42 1.42L20.84 12l-8.92-8.92L10.5 4.5 16 10H4z"/></svg>
         Open guide
       </a>
     </article>
   </div>

.. toctree::
   :maxdepth: 2
   :hidden:

   Set up your environment <dev-env>
   Branching, versioning & releases <dev-git>
   Contribution workflow <dev-steps>
   Import conventions <imports>
   Write & build docs <dev-docs>

.. toctree::
   :caption: Contrib
   :maxdepth: 2
   :hidden:

   Contributing to contrib <contrib>
