window.ChuiAnalyticsOverview = (function () {
    'use strict';

    const API =
        'company_customizations.api.business_analytics.overview.get_overview';

    const COLORS = {
        blue: '#0090FF',
        orange: '#FFA202',
        amber: '#D97706',
        grey: '#89939E'
    };

    let $main = null;
    let overviewData = null;
    let overviewLoading = false;
    let eligibilityInfoExpanded = false;

    const overviewSections = [
        { id: 'chui-overview-parcels', label: 'Parcels', icon: 'fa-cubes' },
        { id: 'chui-overview-merchants', label: 'Merchants', icon: 'fa-building-o' },
        { id: 'chui-overview-apms', label: 'APMs', icon: 'fa-map-marker' }
    ];

    function getContent() {
        return $main.find('#chui-analytics-content');
    }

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

        return (
            (Number(value || 0) / Number(total) * 100).toFixed(1) + '%'
        );
    }

    function safePercent(value, total) {
        if (!total) return 0;

        return Math.max(
            0,
            Math.min(100, (Number(value || 0) / Number(total)) * 100)
        );
    }

    function renderLoading() {
        getContent().html(`
            <div class="chui-loading-placeholder">
                <div class="chui-placeholder-icon">
                    <i class="fa fa-spinner fa-spin"></i>
                </div>
                <h4>Loading Overview</h4>
                <p>Retrieving parcel analytics from ERPNext...</p>
            </div>
        `);
    }

    function renderError(message) {
        getContent().html(`
            <div class="chui-api-error">
                <div class="chui-placeholder-icon error">
                    <i class="fa fa-exclamation-triangle"></i>
                </div>
                <h4>Unable to load Overview</h4>
                <p>${escapeHtml(
                    message || 'An unexpected error occurred.'
                )}</p>
                <button type="button"
                        class="btn btn-default btn-sm"
                        id="chui-retry-overview">
                    <i class="fa fa-refresh"></i> Retry
                </button>
            </div>
        `);
    }

    function load(forceRefresh = false) {
        if (overviewLoading) return;

        if (overviewData && !forceRefresh) {
            renderOverview(overviewData);
            return;
        }

        overviewLoading = true;
        renderLoading();

        frappe.call({
            method: API,
            args: {
                filters: {}
            },
            callback: function (response) {
                overviewLoading = false;

                const result = response.message;

                if (!result || result.success !== true) {
                    renderError(
                        result?.message ||
                        'The Overview API did not return a successful response.'
                    );
                    return;
                }

                overviewData = result;
                renderOverview(result);
            },
            error: function (error) {
                overviewLoading = false;

                console.error('CHUI Overview API error:', error);

                renderError(
                    'Please check your access permissions or contact the ERP administrator.'
                );
            }
        });
    }

    
    // PARCEL SUMMARY CARDS
    function renderParcelBreakdown(label, value, total, color) {
        const share = safePercent(value, total);

        return `
            <div class="chui-parcel-breakdown-item">
                <div class="chui-parcel-breakdown-label">
                    <span>
                        <i class="chui-legend-dot"
                           style="background:${color}"></i>
                        ${escapeHtml(label)}
                    </span>

                    <strong>${formatNumber(value)}</strong>
                </div>

                <div class="chui-parcel-breakdown-percent">
                    ${share.toFixed(1)}%
                </div>
            </div>
        `;
    }

    function renderParcelSummaryCard(config) {
        const total = Number(config.total || 0);
        const b2c = Number(config.b2c || 0);
        const c2c = Number(config.c2c || 0);

        const b2cShare = safePercent(b2c, total);
        const c2cShare = safePercent(c2c, total);

        return `
            <div class="chui-parcel-summary-card">

                <div class="chui-parcel-card-heading">
                    <div>
                        <h5 class="chui-parcel-card-label">
                            ${escapeHtml(config.label)}
                        </h5>

                        <div class="chui-parcel-card-description">
                            ${escapeHtml(config.description)}
                        </div>
                    </div>

                    <span class="chui-metric-icon ${config.accent}">
                        <i class="fa ${config.icon}"></i>
                    </span>
                </div>

                <div class="chui-parcel-card-total">
                    ${formatNumber(total)}
                </div>

                <div class="chui-parcel-card-breakdown">
                    ${renderParcelBreakdown(
                        'B2C',
                        b2c,
                        total,
                        COLORS.blue
                    )}

                    ${renderParcelBreakdown(
                        'C2C',
                        c2c,
                        total,
                        COLORS.orange
                    )}
                </div>

                <div class="chui-parcel-stacked-bar"
                     role="img"
                     aria-label="B2C ${formatNumber(b2c)} and C2C ${formatNumber(c2c)}">

                    <div class="chui-parcel-stacked-b2c"
                         style="width:${b2cShare}%">
                    </div>

                    <div class="chui-parcel-stacked-c2c"
                         style="width:${c2cShare}%">
                    </div>
                </div>

            </div>
        `;
    }

    function renderEligibilityGuide() {
        return `
            <div class="chui-merchant-eligibility-guide">

                <button
                    type="button"
                    class="chui-merchant-guide-toggle"
                    data-action="toggle-eligibility-info"
                    aria-expanded="${eligibilityInfoExpanded}"
                    aria-controls="chui-overview-eligibility-panel"
                >
                    <span class="chui-merchant-guide-label">
                        How merchant attribution works
                    </span>

                    <span class="chui-merchant-guide-action">
                        ${eligibilityInfoExpanded ? 'Hide explanation' : 'Show explanation'}
                    </span>
                </button>

                <div
                    class="chui-merchant-guide-panel"
                    id="chui-overview-eligibility-panel"
                    ${eligibilityInfoExpanded ? '' : 'hidden'}
                >
                    <div class="chui-merchant-guide-content">

                        <div class="chui-merchant-guide-item">
                            <strong>1. Customer matching</strong>
                            <p>
                                Parcels are matched to ERPNext Customers using
                                the sender's phone number first. Email is used
                                only when no phone match is found.
                            </p>
                        </div>

                        <div class="chui-merchant-guide-item">
                            <strong>2. Parcel eligibility</strong>
                            <p>
                                A parcel qualifies when it is a physical B2C
                                or C2C parcel and its matched Customer Group
                                agrees with the parcel classification.
                            </p>
                        </div>

                        <div class="chui-merchant-guide-item">
                            <strong>3. Exclusions</strong>
                            <p>
                                Parcels with unmatched customers, ambiguous
                                phone matches, or classification mismatches
                                are excluded from eligible merchant analytics.
                                They remain visible in data-quality reporting.
                            </p>
                        </div>

                    </div>

                    <button
                        type="button"
                        class="chui-merchant-guide-close"
                        data-action="close-eligibility-info"
                    >
                        Close explanation
                    </button>
                </div>
            </div>
        `;
    }
 
    // DISTRIBUTION
    function renderDistribution(rows, labelKey, total, type) {
        if (!rows || !rows.length) {
            return `
                <div class="chui-empty-state">
                    No distribution data available.
                </div>
            `;
        }

        return rows.map(function (row) {
            const label = row[labelKey] || 'Not Recorded';
            const count = Number(row.parcel_count || 0);
            const share = safePercent(count, total);

            let color = COLORS.grey;

            if (type === 'status') {
                if (String(label).toLowerCase() === 'not recorded') {
                    color = COLORS.amber;
                } else {
                    color = COLORS.blue;
                }
            }

            return `
                <div class="chui-distribution-row">

                    <div class="chui-distribution-label">
                        <span>${escapeHtml(label)}</span>
                        <strong>${formatNumber(count)}</strong>
                    </div>

                    <div class="chui-distribution-track">
                        <div class="chui-distribution-fill"
                             style="width:${share}%;background:${color}">
                        </div>
                    </div>

                    <div class="chui-distribution-percent">
                        ${share.toFixed(1)}%
                    </div>

                </div>
            `;
        }).join('');
    }
   
    // APM RANKINGS
    function renderApmList(rows) {
        if (!rows || !rows.length) {
            return `
                <div class="chui-empty-state">
                    No APM activity recorded.
                </div>
            `;
        }

        const maximum = Math.max(
            ...rows.map(row => Number(row.parcel_count || 0)),
            1
        );

        return rows.slice(0, 8).map(function (row, index) {
            const name = row.apm_name || row.apm_code || 'Unknown APM';
            const showCode = row.apm_code && String(row.apm_code) !== String(name);
            const count = Number(row.parcel_count || 0);
            const share = safePercent(count, maximum);

            return `
                <div class="chui-apm-row">

                    <div class="chui-apm-rank">
                        ${index + 1}
                    </div>

                    <div class="chui-apm-details">

                        <div class="chui-apm-name">
                            ${escapeHtml(name)}
                        </div>

                        <div class="chui-apm-code">
                            ${escapeHtml(row.apm_code || '')}
                        </div>

                        <div class="chui-apm-track">
                            <div class="chui-apm-fill"
                                 style="width:${share}%">
                            </div>
                        </div>

                    </div>

                    <div class="chui-apm-count">
                        ${formatNumber(count)}
                    </div>

                </div>
            `;
        }).join('');
    }
  
    // INSTALLED APM NETWORK
    function renderNetworkSummary(network) {
        network = network || {};

        const installed = Number(network.total_installed_apms || 0);
        const used = Number(network.apms_used_either_role || 0);
        const neverUsed = Number(network.apms_never_used || 0);

        const usedShare = safePercent(used, installed);
        const neverUsedShare = safePercent(neverUsed, installed);

        return `
            <div class="chui-panel chui-network-panel">

                <div class="chui-panel-heading">
                    <div>
                        <h5>Installed APM Network</h5>

                        <p>
                            Usage across all installed locations in the selected dataset
                        </p>
                    </div>

                    <span class="chui-network-utilisation">
                        ${Number(
                            network.network_utilisation_percentage || 0
                        ).toFixed(1)}% utilisation
                    </span>
                </div>

                <div class="chui-network-content">

                    <div class="chui-network-headline">

                        <div class="chui-network-total">
                            <span>Installed APMs</span>
                            <strong>${formatNumber(installed)}</strong>
                        </div>

                        <div class="chui-network-stat used">
                            <span>Used</span>
                            <strong>${formatNumber(used)}</strong>
                            <small>${usedShare.toFixed(1)}%</small>
                        </div>

                        <div class="chui-network-stat unused">
                            <span>Never used</span>
                            <strong>${formatNumber(neverUsed)}</strong>
                            <small>${neverUsedShare.toFixed(1)}%</small>
                        </div>

                    </div>

                    <div class="chui-network-stacked-bar"
                         role="img"
                         aria-label="${formatNumber(used)} used and ${formatNumber(neverUsed)} never used">

                        <div class="chui-network-used-fill"
                             style="width:${usedShare}%">
                        </div>

                        <div class="chui-network-unused-fill"
                             style="width:${neverUsedShare}%">
                        </div>

                    </div>

                    <div class="chui-network-role-breakdown">

                        <div class="chui-network-role">
                            <span>Source only</span>
                            <strong>${formatNumber(network.source_only)}</strong>
                        </div>

                        <div class="chui-network-role">
                            <span>Destination only</span>
                            <strong>${formatNumber(network.destination_only)}</strong>
                        </div>

                        <div class="chui-network-role">
                            <span>Both roles</span>
                            <strong>${formatNumber(network.both_source_and_destination)}</strong>
                        </div>

                    </div>

                    <div class="chui-network-description">
                        Used APMs appear as the source or destination of at least one eligible parcel.
                        “Never used” describes activity in the selected dataset.
                    </div>

                </div>
            </div>
        `;
    }

    
    // DATA QUALITY
    function renderDataQuality(data) {
        data = data || {};

        const total = Number(data.total_physical_parcels || 0);
        const eligible = Number(data.eligible_parcels || 0);
        const excluded = Number(data.excluded_parcels || 0);

        const eligibleShare = safePercent(eligible, total);
        const excludedShare = safePercent(excluded, total);

        const excludedRows = (data.by_status || []).filter(
            row => row.data_quality_status !== 'ELIGIBLE'
        );

        const reasonLabels = {
            CLASSIFICATION_MISMATCH: 'Classification mismatch',
            AMBIGUOUS_PHONE: 'Ambiguous phone match',
            AMBIGUOUS_EMAIL: 'Ambiguous email match',
            UNMATCHED: 'No matching Customer',
            UNCLASSIFIED_CUSTOMER: 'Unclassified Customer'
        };

        const reasons = excludedRows.map(function (row) {
            const status = row.data_quality_status;
            const label = reasonLabels[status] || status;

            return `
                <div class="chui-quality-row">
                    <span>${escapeHtml(label)}</span>
                    <strong>${formatNumber(row.parcel_count)}</strong>
                </div>
            `;
        }).join('');

        const reconciliationPassed =
            data.exclusions_reconcile === true;

        return `
            <div class="chui-quality-summary">

                <div class="chui-quality-total">
                    <span>Total physical parcels assessed</span>
                    <strong>${formatNumber(total)}</strong>
                </div>

                <div class="chui-quality-progress">
                    <div class="chui-quality-eligible"
                         style="width:${eligibleShare}%">
                    </div>

                    <div class="chui-quality-excluded"
                         style="width:${excludedShare}%">
                    </div>
                </div>

                <div class="chui-quality-legend">

                    <span>
                        <i class="chui-legend-dot eligible"></i>
                        Eligible:
                        <strong>${formatNumber(eligible)}</strong>
                        (${eligibleShare.toFixed(1)}%)
                    </span>

                    <span>
                        <i class="chui-legend-dot excluded"></i>
                        Excluded:
                        <strong>${formatNumber(excluded)}</strong>
                        (${excludedShare.toFixed(1)}%)
                    </span>

                </div>

                <div class="chui-quality-description">
                    Eligible parcels have a unique Customer match and
                    matching Customer Group. Excluded parcels do not
                    qualify for eligible parcel and merchant rankings.
                </div>

            </div>

            <div class="chui-quality-reasons">

                <div class="chui-subheading">
                    Exclusion breakdown
                </div>

                ${
                    reasons ||
                    '<div class="chui-empty-state">No excluded parcels.</div>'
                }

                <div class="chui-quality-reconciliation ${
                    reconciliationPassed ? 'passed' : 'warning'
                }">
                    <i class="fa ${
                        reconciliationPassed
                            ? 'fa-check-circle'
                            : 'fa-exclamation-triangle'
                    }"></i>

                    ${
                        reconciliationPassed
                            ? 'Exclusion categories reconcile with total excluded parcels.'
                            : 'Exclusion categories do not reconcile. Review the attribution figures.'
                    }
                </div>

            </div>
        `;
    }    
    // MAIN OVERVIEW
    function renderOverview(data) {
        const summary = data.summary || {};
        const physical = data.parcel_summary || {};
        const quality = data.data_quality || {};
        const network = data.network || {};

        // Inclusive physical parcel totals.
        const physicalTotal = Number(physical.total_parcels || 0);
        const physicalB2C = Number(physical.b2c_parcels || 0);
        const physicalC2C = Number(physical.c2c_parcels || 0);

        // Eligible-only parcel totals.
        const eligibleTotal = Number(summary.total_parcels || 0);
        const eligibleB2C = Number(summary.b2c_parcels || 0);
        const eligibleC2C = Number(summary.c2c_parcels || 0);

        const statuses = data.status_distribution || [];

        const excludedTotal = physical.excluded_parcels ?? quality.excluded_parcels;

        const sourceApms = data.source_apm_activity || [];
        const destinationApms = data.destination_apm_activity || [];

        const generatedAt = data.generated_at
            ? escapeHtml(data.generated_at)
            : 'Not available';

        getContent().html(`
            <div class="chui-overview">
                <!-- HEADER -->

                <div class="chui-view-heading">

                    <div>
                        <h3>Overview</h3>

                        <p>
                            Physical parcel volumes, merchant eligibility
                            and APM network activity
                        </p>
                    </div>

                    <div class="chui-overview-actions">

                        <span class="chui-live-indicator">
                            <i class="fa fa-circle"></i> Live data
                        </span>

                        <button type="button"
                                class="btn btn-default btn-sm"
                                id="chui-refresh-overview">
                            <i class="fa fa-refresh"></i> Refresh
                        </button>

                    </div>
                </div>


                <nav class="chui-overview-nav" aria-label="Overview sections">
                    ${overviewSections.map(section => `
                        <button type="button" data-overview-section="${section.id}">
                            <i class="fa ${section.icon}" aria-hidden="true"></i>
                            ${section.label}
                        </button>
                    `).join('')}
                </nav>

                <section class="chui-overview-section" aria-labelledby="chui-overview-parcels">
                    <h4 id="chui-overview-parcels" tabindex="-1">Parcels</h4>

                    <div class="chui-parcel-summary-grid">

                        ${renderParcelSummaryCard({
                            label: 'Total Physical Parcels',
                            description:
                                'All physical B2C and C2C parcels, including excluded records.',
                            total: physicalTotal,
                            b2c: physicalB2C,
                            c2c: physicalC2C,
                            icon: 'fa-cubes',
                            accent: 'blue'
                        })}

                        ${renderParcelSummaryCard({
                            label: 'Eligible Parcels',
                            description:
                                'Parcels with a unique Customer match and matching classification.',
                            total: eligibleTotal,
                            b2c: eligibleB2C,
                            c2c: eligibleC2C,
                            icon: 'fa-check-circle',
                            accent: 'green'
                        })}

                    </div>

                    <div class="chui-overview-eligibility">
                        <div class="chui-excluded-summary">
                            <span class="chui-metric-icon warning">
                                <i class="fa fa-filter" aria-hidden="true"></i>
                            </span>
                            <div>
                                <h5>Excluded Parcels</h5>
                                <p>${percentage(excludedTotal, physicalTotal)} of physical parcels failed eligibility checks</p>
                            </div>
                            <strong>${formatNumber(excludedTotal)}</strong>
                        </div>
                        ${renderEligibilityGuide()}
                    </div>

                    <div class="chui-panel chui-overview-status">

                        <div class="chui-panel-heading">
                            <div>
                                <h5>Parcel Status</h5>

                                <p>
                                    Eligible parcels grouped by their latest
                                    recorded status
                                </p>
                            </div>
                        </div>

                        <div class="chui-panel-body">
                            ${renderDistribution(
                                statuses,
                                'status',
                                eligibleTotal,
                                'status'
                            )}
                        </div>

                    </div>
                </section>

                <section class="chui-overview-section" aria-labelledby="chui-overview-merchants">
                    <h4 id="chui-overview-merchants" tabindex="-1">Merchants</h4>

                    <div class="chui-panel chui-quality-panel">

                        <div class="chui-panel-heading">

                            <div>
                                <h5>Merchant Attribution</h5>

                                <p>
                                    Customer matching and classification checks
                                    for merchant rankings
                                </p>
                            </div>

                            <span class="chui-quality-badge">
                                ${formatNumber(quality.excluded_parcels)} excluded
                            </span>

                        </div>

                        <div class="chui-quality-layout">
                            ${renderDataQuality(quality)}
                        </div>

                    </div>
                </section>

                <section class="chui-overview-section" aria-labelledby="chui-overview-apms">
                    <h4 id="chui-overview-apms" tabindex="-1">APMs</h4>

                    ${renderNetworkSummary(network)}

                    <div class="chui-overview-grid">
                        <div class="chui-panel">

                            <div class="chui-panel-heading">
                                <div>
                                    <h5>Source APM Activity</h5>

                                    <p>
                                        Top 8 source APM identifiers by eligible
                                        parcel volume
                                    </p>
                                </div>
                            </div>

                            <div class="chui-panel-body">
                                ${renderApmList(sourceApms)}
                            </div>

                        </div>


                        <div class="chui-panel">

                            <div class="chui-panel-heading">
                                <div>
                                    <h5>Destination APM Activity</h5>

                                    <p>
                                        Top 8 destination APM identifiers by
                                        eligible parcel volume
                                    </p>
                                </div>
                            </div>

                            <div class="chui-panel-body">
                                ${renderApmList(destinationApms)}
                            </div>

                        </div>

                    </div>
                </section>

                <div class="chui-data-timestamp">
                    <span>Data generated: ${generatedAt}</span>

                    <span>
                        Figures reflect the current selected dataset
                    </span>
                </div>
            </div>
        `);
    }
    
    // EVENT BINDING
    function bindEvents() {
        $main.off('.chuiOverview');

        $main.on(
            'click.chuiOverview',
            '[data-action="toggle-eligibility-info"], [data-action="close-eligibility-info"]',
            function (event) {
                event.preventDefault();
                event.stopImmediatePropagation();
                event.stopPropagation();

                const guide = this.closest(
                    '.chui-merchant-eligibility-guide'
                );

                if (!guide) return;

                const toggle = guide.querySelector(
                    '[data-action="toggle-eligibility-info"]'
                );

                const panel = guide.querySelector(
                    '#chui-overview-eligibility-panel'
                );

                const actionLabel = guide.querySelector(
                    '.chui-merchant-guide-action'
                );

                if (!toggle || !panel) {
                    console.error('Eligibility guide elements not found.');
                    return;
                }

                const isToggleButton = this.matches(
                    '[data-action="toggle-eligibility-info"]'
                );

                eligibilityInfoExpanded = isToggleButton
                    ? panel.hidden
                    : false;

                panel.hidden = !eligibilityInfoExpanded;

                toggle.setAttribute(
                    'aria-expanded',
                    String(eligibilityInfoExpanded)
                );

                if (actionLabel) {
                    actionLabel.textContent = eligibilityInfoExpanded
                        ? 'Hide explanation'
                        : 'Show explanation';
                }

                if (!isToggleButton) {
                    toggle.focus();
                }
            }
        );
    }

    // INITIALISATION
    function init(mainElement) {
        $main = mainElement;

        bindEvents();
    }

    return {
        init: init,

        render: function () {
            load(false);
        },

        refresh: function () {
            load(true);
        }
    };

})();
