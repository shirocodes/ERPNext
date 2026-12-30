frappe.pages['business-analytics'].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({
        parent: wrapper,
        title: 'Business Analytics',
        single_column: true
    });

    const $main = $(page.main);

    page.page_actions.append(`
        <span class="chui-page-wordmark"
              style="align-self: center; color: var(--blue-600, #006fc4);
                     font-size: 1rem; font-weight: 700; letter-spacing: 0.04em;">
            CHUI
        </span>
    `);

    let currentView = 'overview';
    const filterControls = {};
    const filterFields = {
        from_date: { label: 'From date', fieldtype: 'Date' },
        to_date: { label: 'To date', fieldtype: 'Date' },
        merchant: { label: 'Merchant', fieldtype: 'Link', options: 'Customer' },
        apm: { label: 'APM', fieldtype: 'Link', options: 'Location' },
        group_by: {
            label: 'Group by', fieldtype: 'Select',
            options: ['Whole range', 'Daily', 'Weekly', 'Monthly']
        }
    };

    const views = {
        overview: {
            title: 'Overview',
            description: 'A consolidated view of eligible parcel activity, classification, status and data quality.'
        },
        merchants: {
            title: 'Merchants',
            description: 'Explore merchant parcel volumes, B2C and C2C distribution, rankings and merchant-level activity.'
        },
        apms: {
            title: 'APMs',
            description: 'Analyse source and destination APM activity, parcel volumes and merchant concentration.',
            filters: ['from_date', 'to_date', 'merchant', 'apm', 'group_by'],
            applyFilters: filters => window.ChuiAnalyticsAPMs.setFilters(filters)
        },
        revenue: {
            title: 'Revenue',
            description: 'Revenue and payment analytics will become available when the underlying payment data is ready.'
        }
    };

    function escapeHtml(value) {
        return String(value ?? '').replace(/[&<>"']/g, function (char) {
            return {
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                '"': '&quot;',
                "'": '&#39;'
            }[char];
        });
    }

    function formatNumber(value) {
        return Number(value || 0).toLocaleString('en-KE');
    }

    function percentage(value, total) {
        if (!total) return '0.0%';
        return ((Number(value || 0) / Number(total)) * 100).toFixed(1) + '%';
    }

    function initFilters() {
        const $bar = $main.find('.chui-analytics-filters');
        for (const [fieldname, df] of Object.entries(filterFields)) {
            const $field = $('<div class="chui-analytics-filter"></div>')
                .insertBefore($bar.find('.chui-analytics-filter-actions'));
            const control = frappe.ui.form.make_control({
                parent: $field, df: { ...df, fieldname }, render_input: true
            });
            filterControls[fieldname] = { control, $field };
        }

        filterControls.apm.control.get_query = () => ({
            filters: { custom_box_code: ['is', 'set'] }
        });

        $bar.on('submit', async function (event) {
            event.preventDefault();
            const view = views[currentView];
            const $apply = $bar.find('[type="submit"]');
            if (!view.applyFilters || $apply.prop('disabled')) return;

            const filters = {};
            for (const field of view.filters) {
                const value = filterControls[field].control.get_value();
                if (value) filters[field] = value;
            }
            if (filters.from_date && filters.to_date && filters.from_date > filters.to_date) {
                frappe.msgprint('From date cannot be later than To date.');
                return;
            }

            $apply.prop('disabled', true);
            try {
                if (filters.apm) {
                    const location = await frappe.db.get_value('Location', { name: filters.apm }, 'custom_box_code');
                    const code = String(location.message?.custom_box_code || '').trim();
                    if (!code || code === '0') {
                        frappe.msgprint('Select a Location with an APM code.');
                        return;
                    }
                    filters.apm = code;
                }
                if (view === views[currentView]) view.applyFilters(filters);
            } catch (error) {
                console.error('Business Analytics filter error:', error);
            } finally {
                $apply.prop('disabled', false);
            }
        });

        $bar.on('click', '[data-action="reset-filters"]', async function () {
            const view = views[currentView];
            const $apply = $bar.find('[type="submit"]');
            if ($apply.prop('disabled')) return;
            $apply.prop('disabled', true);
            try {
                await Promise.all(view.filters.map(field => filterControls[field].control.set_value(
                    field === 'group_by' ? 'Whole range' : ''
                )));
                if (view === views[currentView]) view.applyFilters({});
            } finally {
                $apply.prop('disabled', false);
            }
        });
    }

    function renderFilters(view) {
        const fields = view.filters || [];
        $main.find('.chui-analytics-filters').toggle(fields.length > 0);
        for (const [field, { $field }] of Object.entries(filterControls)) {
            $field.toggle(fields.includes(field));
        }
    }

    function renderDashboard() {
        $main.html(`
            <div class="chui-analytics">

                <div class="chui-analytics-toolbar">
                    <div class="chui-tabs" role="tablist"
                         aria-label="Business analytics views">

                        <button class="chui-tab active" type="button"
                                role="tab" aria-selected="true"
                                data-view="overview">
                            <span class="chui-tab-icon">
                                <i class="fa fa-th-large"></i>
                            </span>
                            Overview
                        </button>

                        <button class="chui-tab" type="button"
                                role="tab" aria-selected="false"
                                data-view="merchants">
                            <span class="chui-tab-icon">
                                <i class="fa fa-building"></i>
                            </span>
                            Merchants
                        </button>

                        <button class="chui-tab" type="button"
                                role="tab" aria-selected="false"
                                data-view="apms">
                            <span class="chui-tab-icon">
                                <i class="fa fa-map-marker"></i>
                            </span>
                            APMs
                        </button>

                        <button class="chui-tab" type="button"
                                role="tab" aria-selected="false"
                                data-view="revenue">
                            <span class="chui-tab-icon">
                                <i class="fa fa-line-chart"></i>
                            </span>
                            Revenue
                            <span class="chui-pending-dot"></span>
                        </button>

                    </div>
                </div>

                <div class="chui-global-filter-placeholder">
                    <div class="chui-filter-heading">
                        <i class="fa fa-sliders"></i>
                        <strong>Global Filters</strong>
                    </div>
                    <span>
                        This is pending implementation.
                    </span>
                </div>

                <form class="chui-global-filter-placeholder chui-analytics-filters" style="display: none">
                    <div class="chui-analytics-filter-actions">
                        <button type="submit" class="btn btn-primary btn-sm">Apply filters</button>
                        <button type="button" class="btn btn-default btn-sm" data-action="reset-filters">Reset</button>
                    </div>
                </form>

                <div class="chui-view-content" id="chui-analytics-content">
                </div>
                <div class="chui-view-content" id="chui-apms-content" style="display: none"></div>

                <div class="chui-analytics-footer">
                    <span>CHUI BUSINESS ANALYTICS</span>
                    <span>Powered by ERPNext</span>
                </div>

            </div>
        `);

        // Initialise modules only after the content container exists.
        window.ChuiAnalyticsOverview.init($main);
        window.ChuiAnalyticsMerchants.init($main);
        window.ChuiAnalyticsAPMs.init($main);
        initFilters();

        renderView('overview');
    }



    function renderView(viewName) {
        if (!views[viewName]) return;

        currentView = viewName;
        $main.find('#chui-analytics-content').toggle(viewName !== 'apms');
        $main.find('#chui-apms-content').toggle(viewName === 'apms');
        renderFilters(views[viewName]);
        $main.find('.chui-global-filter-placeholder').not('.chui-analytics-filters')
            .toggle(!views[viewName].filters);

        $main.find('.chui-tab')
            .removeClass('active')
            .attr('aria-selected', 'false');

        $main.find(`.chui-tab[data-view="${viewName}"]`)
            .addClass('active')
            .attr('aria-selected', 'true');

        if (viewName === 'overview') {
            window.ChuiAnalyticsOverview.render();
            return;
        }

        if (viewName === 'merchants') {
            window.ChuiAnalyticsMerchants.render();
            return;
        }

        if (viewName === 'apms') {
            window.ChuiAnalyticsAPMs.render();
            return;
        }

        const $content = $('#chui-analytics-content');
        const view = views[viewName];

        if (viewName === 'revenue') {
            $content.html(`
                <div class="chui-view-heading">
                    <div>
                        <h3>${view.title}</h3>
                        <p>${view.description}</p>
                    </div>
                    <span class="chui-status-badge pending">
                        <i class="fa fa-clock-o"></i>
                        Pending Population
                    </span>
                </div>

                <div class="chui-revenue-notice">
                    <div class="chui-revenue-icon">
                        <i class="fa fa-bar-chart"></i>
                    </div>
                    <div>
                        <h3>Revenue analytics coming soon</h3>
                        <p>
                            The Revenue section is part of the Business Analytics
                            solution. Its financial metrics will be activated
                            once parcel payment data and revenue attribution
                            have been fully validated.
                        </p>
                        <span>
                            No incomplete or unverified financial figures
                            are being presented.
                        </span>
                    </div>
                </div>

                <div class="chui-placeholder-grid">
                    <div class="chui-placeholder-card">
                        <span>Revenue Generated</span>
                        <strong>Pending</strong>
                        <small>Awaiting payment mapping</small>
                    </div>
                    <div class="chui-placeholder-card">
                        <span>Payments Collected</span>
                        <strong>Pending</strong>
                        <small>Awaiting payment mapping</small>
                    </div>
                    <div class="chui-placeholder-card">
                        <span>Outstanding Payments</span>
                        <strong>Pending</strong>
                        <small>Awaiting payment mapping</small>
                    </div>
                    <div class="chui-placeholder-card">
                        <span>Average Revenue per Parcel</span>
                        <strong>Pending</strong>
                        <small>Awaiting payment mapping</small>
                    </div>
                </div>
            `);
            return;
        }

        $content.html(`
            <div class="chui-view-heading">
                <div>
                    <h3>${view.title}</h3>
                    <p>${view.description}</p>
                </div>
            </div>

            <div class="chui-loading-placeholder">
                <div class="chui-placeholder-icon">
                    <i class="fa fa-bar-chart"></i>
                </div>
                <h4>${view.title} dashboard</h4>
                <p>
                    The dashboard layout is ready. Data integration and
                    visualisations will be connected in the next development step.
                </p>
            </div>
        `);
    }

    $main.on('click', '.chui-tab', function () {
        renderView($(this).attr('data-view'));
    });

    $main.on('chui:apm-selected', function (_event, locationId) {
        filterControls.apm.control.set_value(locationId || '');
    });


    
    frappe.require(
        '/assets/company_customizations/js/business_analytics/overview.js',
        function () {
            if (!window.ChuiAnalyticsOverview) {
                frappe.msgprint(
                    'Unable to load the Overview analytics module.'
                );
                return;
            }

            frappe.require(
                '/assets/company_customizations/js/business_analytics/merchants.js',
                function () {
                    if (!window.ChuiAnalyticsMerchants) {
                        frappe.msgprint(
                            'Unable to load the Merchants analytics module.'
                        );
                        return;
                    }

                    frappe.require(
                        '/assets/company_customizations/js/business_analytics/apms.js',
                        function () {
                            if (!window.ChuiAnalyticsAPMs) {
                                frappe.msgprint(
                                    'Unable to load the APM analytics module.'
                                );
                                return;
                            }

                            renderDashboard();
                        }
                    );
                }
            );
        }
    );

};
