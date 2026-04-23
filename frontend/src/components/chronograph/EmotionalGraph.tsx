"use client";

import React, { useEffect, useRef, useMemo } from "react";
import * as d3 from "d3";

interface EmotionalPoint {
  id: string;
  story_position: number;
  emotional_point_id: string;
  valence: number;
  arousal: number;
  display_color: string;
}

interface EntityLane {
  entity: {
    id: string;
    entity_id: string;
    name: string;
    symbol: string;
    symbol_color: string;
  };
  points: EmotionalPoint[];
}

interface EmotionalGraphProps {
  entityLanes: EntityLane[];
  width?: number;
  height?: number;
  showLegend?: boolean;
  onPointClick?: (point: EmotionalPoint, entity: EntityLane["entity"]) => void;
}

export function EmotionalGraph({
  entityLanes,
  width = 800,
  height = 400,
  showLegend = true,
  onPointClick,
}: EmotionalGraphProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);

  // Calculate dimensions
  const margin = { top: 20, right: 120, bottom: 40, left: 50 };
  const innerWidth = width - margin.left - margin.right;
  const innerHeight = height - margin.top - margin.bottom;

  // Scales
  const xScale = useMemo(() => {
    const allPositions = entityLanes.flatMap((lane) =>
      lane.points.map((p) => p.story_position)
    );
    const extent = d3.extent(allPositions) as [number, number];
    return d3.scaleLinear().domain(extent[0] !== undefined ? extent : [0, 1]).range([0, innerWidth]);
  }, [entityLanes, innerWidth]);

  const yScale = useMemo(
    () =>
      d3.scaleLinear()
        .domain([-1, 1]) // Valence range
        .range([innerHeight, 0]),
    [innerHeight]
  );

  // Line generator
  const lineGenerator = useMemo(
    () =>
      d3.line<EmotionalPoint>()
        .x((d) => xScale(d.story_position))
        .y((d) => yScale(d.valence))
        .curve(d3.curveMonotoneX),
    [xScale, yScale]
  );

  useEffect(() => {
    if (!svgRef.current) return;

    const svg = d3.select(svgRef.current);
    svg.selectAll("*").remove();

    // Create main group
    const g = svg
      .append("g")
      .attr("transform", `translate(${margin.left},${margin.top})`);

    // Add grid lines
    const gridGroup = g.append("g").attr("class", "grid");

    // Horizontal grid (valence levels)
    [-1, -0.5, 0, 0.5, 1].forEach((val) => {
      gridGroup
        .append("line")
        .attr("x1", 0)
        .attr("x2", innerWidth)
        .attr("y1", yScale(val))
        .attr("y2", yScale(val))
        .attr("stroke", val === 0 ? "#666" : "#333")
        .attr("stroke-dasharray", val === 0 ? "none" : "4,4")
        .attr("opacity", 0.5);
    });

    // X Axis (Story Position)
    const xAxis = d3.axisBottom(xScale).ticks(10).tickFormat((d) => `${(d as number * 100).toFixed(0)}%`);
    g.append("g")
      .attr("transform", `translate(0,${innerHeight})`)
      .call(xAxis)
      .attr("color", "#888");

    // Y Axis (Valence)
    const yAxis = d3.axisLeft(yScale).ticks(5).tickFormat((d) => {
      const v = d as number;
      if (v === 1) return "Positive";
      if (v === -1) return "Negative";
      if (v === 0) return "Neutral";
      return "";
    });
    g.append("g").call(yAxis).attr("color", "#888");

    // Axis labels
    g.append("text")
      .attr("transform", `translate(${innerWidth / 2},${innerHeight + 35})`)
      .style("text-anchor", "middle")
      .style("fill", "#888")
      .style("font-size", "12px")
      .text("Story Progress");

    g.append("text")
      .attr("transform", "rotate(-90)")
      .attr("y", -40)
      .attr("x", -innerHeight / 2)
      .style("text-anchor", "middle")
      .style("fill", "#888")
      .style("font-size", "12px")
      .text("Emotional Valence");

    // Draw entity lines
    entityLanes.forEach((lane) => {
      if (lane.points.length < 2) return;

      // Sort points by position
      const sortedPoints = [...lane.points].sort(
        (a, b) => a.story_position - b.story_position
      );

      // Draw line
      g.append("path")
        .datum(sortedPoints)
        .attr("fill", "none")
        .attr("stroke", lane.entity.symbol_color)
        .attr("stroke-width", 2)
        .attr("opacity", 0.8)
        .attr("d", lineGenerator);

      // Draw points
      g.selectAll(`.point-${lane.entity.entity_id}`)
        .data(sortedPoints)
        .enter()
        .append("circle")
        .attr("class", `point-${lane.entity.entity_id}`)
        .attr("cx", (d) => xScale(d.story_position))
        .attr("cy", (d) => yScale(d.valence))
        .attr("r", 5)
        .attr("fill", (d) => d.display_color || lane.entity.symbol_color)
        .attr("stroke", "#fff")
        .attr("stroke-width", 1)
        .style("cursor", "pointer")
        .on("mouseover", function (event, d) {
          d3.select(this).attr("r", 8);

          if (tooltipRef.current) {
            tooltipRef.current.style.display = "block";
            tooltipRef.current.style.left = `${event.pageX + 10}px`;
            tooltipRef.current.style.top = `${event.pageY - 10}px`;
            tooltipRef.current.innerHTML = `
              <strong>${lane.entity.name}</strong><br/>
              Position: ${(d.story_position * 100).toFixed(0)}%<br/>
              Valence: ${d.valence.toFixed(2)}<br/>
              Arousal: ${d.arousal.toFixed(2)}
            `;
          }
        })
        .on("mouseout", function () {
          d3.select(this).attr("r", 5);
          if (tooltipRef.current) {
            tooltipRef.current.style.display = "none";
          }
        })
        .on("click", (event, d) => {
          if (onPointClick) {
            onPointClick(d, lane.entity);
          }
        });
    });

    // Legend
    if (showLegend) {
      const legend = g
        .append("g")
        .attr("transform", `translate(${innerWidth + 10}, 0)`);

      entityLanes.forEach((lane, i) => {
        const legendItem = legend
          .append("g")
          .attr("transform", `translate(0, ${i * 25})`);

        legendItem
          .append("rect")
          .attr("width", 15)
          .attr("height", 15)
          .attr("fill", lane.entity.symbol_color)
          .attr("rx", 3);

        legendItem
          .append("text")
          .attr("x", 20)
          .attr("y", 12)
          .style("fill", "#ccc")
          .style("font-size", "11px")
          .text(`${lane.entity.symbol} ${lane.entity.name}`);
      });
    }
  }, [entityLanes, innerWidth, innerHeight, xScale, yScale, lineGenerator, showLegend, onPointClick, margin.left, margin.top]);

  return (
    <div className="relative">
      <svg
        ref={svgRef}
        width={width}
        height={height}
        className="bg-gray-900 rounded-lg"
      />
      <div
        ref={tooltipRef}
        className="fixed bg-gray-800 text-white text-sm p-2 rounded shadow-lg z-50 pointer-events-none"
        style={{ display: "none" }}
      />
    </div>
  );
}

export default EmotionalGraph;
